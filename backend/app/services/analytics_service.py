"""Shop analytics across shifts S01–S10 (ideas 04 and 06), built on the same aggregates as the shift screen."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from statistics import mean

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.compare import Comparison, compare
from app.analytics.notes_cluster import THRESHOLD, TextItem, cluster_texts, similarity
from app.analytics.plan import DayPlan, ProductTargetCheck, plan_by_day, target_checks
from app.analytics.repairs import cluster_repairs, is_repair_signal
from app.domain.oee import OEEResult, Ratios
from app.db.models import AuditLogRow
from app.domain.categories import StopCategory
from app.domain.oee import compute_oee
from app.domain.records import ShiftKey
from app.domain.matcher import match_stops
from app.engine.engine import EventEngine
from app.services import shift_service
from app.services.workflow import WorkflowError
from app.services.review_service import CLARIFY_BUCKET, UNREVIEWED_BUCKET, DecisionRequest, ReviewService


@dataclass(frozen=True, slots=True)
class Episode:
    machine_id: str
    shift_id: str
    stop_record_id: str
    day: str
    start: datetime
    end: datetime | None
    minutes: float
    note: str
    message: str | None
    category: str | None
    status: str
    shift_preliminary: bool


@dataclass(frozen=True, slots=True)
class LossCluster:
    cluster_id: str
    machine_id: str
    label: str
    episodes: tuple[Episode, ...]
    minutes: float
    share_of_stop: float
    shifts: tuple[str, ...]
    categories: dict[str, float]
    confirmed: int
    includes_partial_shift: bool


@dataclass(frozen=True, slots=True)
class MachineLosses:
    machine_id: str
    products: tuple[str, ...]
    shifts: tuple[str, ...]
    stop_minutes: float
    recurring: tuple[LossCluster, ...]
    single: tuple[LossCluster, ...]


@dataclass(frozen=True, slots=True)
class RecurringLosses:
    machines: tuple[MachineLosses, ...]


@dataclass(frozen=True, slots=True)
class PlanReport:
    days: tuple[DayPlan, ...]
    targets: tuple[ProductTargetCheck, ...]


class ClusterConfirm(BaseModel):
    category: StopCategory = StopCategory.OTHER
    comment: str = Field(min_length=1, max_length=300)
    actor: str = Field(default="master", max_length=64)


class ImprovementIn(BaseModel):
    machine_id: str = Field(max_length=32)
    cluster_id: str = Field(max_length=32)
    label: str = Field(max_length=300)
    action: str = Field(min_length=3, max_length=1000)
    owner: str = Field(default="начальник цеха", max_length=120)
    review_after_shifts: int = Field(default=5, ge=1, le=60)
    baseline_minutes: float | None = None
    baseline_episodes: int | None = None


@dataclass(frozen=True, slots=True)
class ImprovementMetrics:
    shifts: int
    minutes_per_shift: float
    episodes_per_shift: float
    quality: float


@dataclass(frozen=True, slots=True)
class ImprovementComparison:
    target_shifts: int
    observed_after: int
    before: ImprovementMetrics | None
    after: ImprovementMetrics | None


@dataclass(frozen=True, slots=True)
class Improvement:
    id: int
    created_at: datetime
    machine_id: str
    cluster_id: str
    label: str
    action: str
    owner: str
    review_after_shifts: int
    baseline_minutes: float | None
    baseline_episodes: int | None
    comparison: ImprovementComparison | None = None


class AnalyticsService:
    def __init__(self, review: ReviewService) -> None:
        self.review = review

    def _episodes(self, session: Session, engine: EventEngine) -> list[Episode]:
        """Every stop that has a master note, with its effective category (decision > AI proposal)."""
        episodes = []
        for key in engine.keys():
            agg = engine.get(key)
            preliminary = compute_oee(agg).coverage.preliminary
            for r in self.review.shift_review(session, agg, use_llm=False).stops:
                note = " ".join(n.comment for n in r.stop.notes).strip()
                if not note:
                    continue
                episodes.append(Episode(
                    machine_id=key.machine_id,
                    shift_id=key.shift_id,
                    stop_record_id=r.stop.record_id,
                    day=agg.shift.start.date().isoformat(),
                    start=r.stop.start,
                    end=r.stop.end,
                    minutes=r.stop.duration_s / 60,
                    note=note,
                    message=" ".join(m.text for m in r.stop.messages) or None,
                    category=r.effective_category,
                    status=r.status,
                    shift_preliminary=preliminary,
                ))
        return episodes

    def recurring_losses(self, session: Session, machine_id: str | None = None) -> RecurringLosses:
        engine = shift_service.load_aggregates(session)
        episodes = self._episodes(session, engine)
        machines = []
        for mid in sorted({k.machine_id for k in engine.keys()}):
            if machine_id and mid != machine_id:
                continue
            keys = [k for k in engine.keys() if k.machine_id == mid]
            stop_min = sum(compute_oee(engine.get(k)).times.stop_min for k in keys)
            by_ref = {f"{e.shift_id}/{e.stop_record_id}": e for e in episodes if e.machine_id == mid}
            clusters = []
            for c in cluster_texts([TextItem(ref, e.note) for ref, e in by_ref.items()], scope=mid):
                eps = tuple(sorted((by_ref[r] for r in c.refs), key=lambda e: e.start))
                minutes = sum(e.minutes for e in eps)
                cats: dict[str, float] = {}
                for e in eps:
                    bucket = CLARIFY_BUCKET if e.status == "needs_clarification" else (e.category or UNREVIEWED_BUCKET)
                    cats[bucket] = cats.get(bucket, 0) + e.minutes
                clusters.append(LossCluster(
                    cluster_id=c.cluster_id,
                    machine_id=mid,
                    label=c.label,
                    episodes=eps,
                    minutes=minutes,
                    share_of_stop=minutes / stop_min if stop_min else 0.0,
                    shifts=tuple(e.shift_id for e in eps),
                    categories=cats,
                    confirmed=sum(1 for e in eps if e.status in ("confirmed", "corrected")),
                    includes_partial_shift=any(e.shift_preliminary for e in eps),
                ))
            clusters.sort(key=lambda c: -c.minutes)
            machines.append(MachineLosses(
                machine_id=mid,
                products=tuple(sorted({engine.get(k).shift.product for k in keys})),
                shifts=tuple(sorted(k.shift_id for k in keys)),
                stop_minutes=stop_min,
                recurring=tuple(c for c in clusters if len(c.episodes) >= 2),
                single=tuple(c for c in clusters if len(c.episodes) < 2),
            ))
        return RecurringLosses(machines=tuple(machines))

    def find_cluster(self, session: Session, cluster_id: str) -> LossCluster | None:
        for machine in self.recurring_losses(session).machines:
            for c in (*machine.recurring, *machine.single):
                if c.cluster_id == cluster_id:
                    return c
        return None

    def confirm_cluster(self, session: Session, cluster_id: str, body: ClusterConfirm) -> LossCluster | None:
        """Master confirms one category + clarification for every episode of a recurring cause."""
        cluster = self.find_cluster(session, cluster_id)
        if cluster is None:
            return None
        if any(e.status == "needs_clarification" for e in cluster.episodes):
            raise WorkflowError(409, "Сначала разберите спорные остановки по отдельности")
        engine = shift_service.load_aggregates(session)
        for e in cluster.episodes:
            agg = engine.get(ShiftKey(e.machine_id, e.shift_id))
            self.review.record_decision(session, agg, e.stop_record_id, DecisionRequest(
                action="correct", category=body.category, comment=body.comment, actor=body.actor,
            ))
        session.commit()
        return self.find_cluster(session, cluster_id)

    def plan(self, session: Session) -> PlanReport:
        engine = shift_service.load_aggregates(session)
        aggs = [engine.get(k) for k in engine.keys()]
        return PlanReport(days=tuple(plan_by_day(aggs)), targets=tuple(target_checks(aggs)))


# ---------- improvements (PDCA «Проверить улучшение»), stored in audit_log ----------

def _shift_signature(agg) -> list[str | float | int]:
    shift = agg.shift
    return [shift.product, shift.active_cavities, shift.ideal_cycle_s, shift.planned_seconds]


def _improvement_metrics(aggs, label: str) -> ImprovementMetrics | None:
    if not aggs:
        return None
    shifts = []
    for agg in aggs:
        similar = [stop for stop in match_stops(agg) if any(similarity(note.comment, label) >= THRESHOLD
                                                            for note in stop.notes)]
        shifts.append((len(similar), sum(stop.duration_s / 60 for stop in similar), compute_oee(agg).ratios.quality))
    return ImprovementMetrics(len(shifts), mean(row[1] for row in shifts),
                              mean(row[0] for row in shifts), mean(row[2] for row in shifts))


def _machine_aggregates(session: Session, machine_id: str):
    engine = shift_service.load_aggregates(session)
    return sorted((engine.get(key) for key in engine.keys() if key.machine_id == machine_id),
                  key=lambda agg: agg.shift.start)


def _comparable(aggs, signature: list, label: str, boundary: datetime, limit: int) -> ImprovementComparison:
    eligible = []
    for agg in aggs:
        if _shift_signature(agg) == signature:
            result = compute_oee(agg)
            if result.is_final and not result.coverage.preliminary and result.ratios.quality is not None:
                eligible.append(agg)
    past = [agg for agg in eligible if agg.shift.start <= boundary][-limit:]
    future = [agg for agg in eligible if agg.shift.start > boundary][:limit]
    return ImprovementComparison(limit, len(future), _improvement_metrics(past, label),
                                 _improvement_metrics(future, label) if len(future) == limit else None)


def create_improvement(session: Session, body: ImprovementIn, actor: str | None = None) -> Improvement:
    aggs = _machine_aggregates(session, body.machine_id)
    payload = body.model_dump()
    if aggs:
        reference = aggs[-1].shift.start
        payload.update(reference=reference.isoformat(), signature=_shift_signature(aggs[-1]))
    row = AuditLogRow(
        ts=datetime.now(timezone.utc), actor=actor or body.owner, action="improvement.create", entity="improvement",
        entity_key=f"{body.machine_id}/{body.cluster_id}", before=None, after=payload,
    )
    session.add(row)
    session.commit()
    return _improvement(row, aggs)


def list_improvements(session: Session, machine_id: str | None = None) -> list[Improvement]:
    stmt = select(AuditLogRow).where(AuditLogRow.entity == "improvement").order_by(AuditLogRow.id.desc())
    histories = {}
    items = []
    for row in session.scalars(stmt):
        machine = (row.after or {}).get("machine_id", "")
        if machine_id and machine != machine_id:
            continue
        if machine not in histories:
            histories[machine] = _machine_aggregates(session, machine)
        items.append(_improvement(row, histories[machine]))
    return items


def _improvement(row: AuditLogRow, aggs) -> Improvement:
    a = row.after or {}
    comparison = _comparable(aggs, a["signature"], a["label"], datetime.fromisoformat(a["reference"]),
                             a["review_after_shifts"]) if "reference" in a else None
    return Improvement(
        id=row.id, created_at=row.ts, machine_id=a.get("machine_id", ""), cluster_id=a.get("cluster_id", ""),
        label=a.get("label", ""), action=a.get("action", ""), owner=a.get("owner", ""),
        review_after_shifts=a.get("review_after_shifts", 0), baseline_minutes=a.get("baseline_minutes"),
        baseline_episodes=a.get("baseline_episodes"), comparison=comparison,
    )


# ---------- idea 05: history of similar repairs ----------

@dataclass(frozen=True, slots=True)
class RepairLink:
    id: int
    created_at: datetime
    same_unit: bool
    unit: str | None
    ticket: str | None
    comment: str | None
    actor: str


@dataclass(frozen=True, slots=True)
class RepairHistory:
    cluster_id: str
    machine_id: str
    signal: str
    note: str
    episodes: tuple[Episode, ...]
    minutes: float
    repeat_days: tuple[int, ...]  # days between consecutive episodes
    unconfirmed: int  # episodes still awaiting the master's clarification
    links: tuple[RepairLink, ...]


class RepairLinkIn(BaseModel):
    same_unit: bool
    unit: str | None = Field(default=None, max_length=120)
    ticket: str | None = Field(default=None, max_length=60)
    comment: str | None = Field(default=None, max_length=500)
    actor: str = Field(default="механик", max_length=64)


def _repair_links(session: Session) -> dict[str, list[RepairLink]]:
    rows = session.scalars(
        select(AuditLogRow).where(AuditLogRow.entity == "repair_link").order_by(AuditLogRow.id.desc())
    )
    out: dict[str, list[RepairLink]] = {}
    for r in rows:
        a = r.after or {}
        out.setdefault(r.entity_key, []).append(RepairLink(
            id=r.id, created_at=r.ts, same_unit=bool(a.get("same_unit")), unit=a.get("unit"),
            ticket=a.get("ticket"), comment=a.get("comment"), actor=r.actor,
        ))
    return out


def _repairs(svc: AnalyticsService, session: Session, machine_id: str | None) -> list[RepairHistory]:
    engine = shift_service.load_aggregates(session)
    episodes = [e for e in svc._episodes(session, engine) if is_repair_signal(e.message)]
    links = _repair_links(session)
    result = []
    for mid in sorted({e.machine_id for e in episodes}):
        if machine_id and mid != machine_id:
            continue
        own = {f"{e.shift_id}/{e.stop_record_id}": e for e in episodes if e.machine_id == mid}
        for c in cluster_repairs([(ref, e.message or "", e.note) for ref, e in own.items()], mid):
            eps = tuple(sorted((own[r] for r in c.refs), key=lambda e: e.start))
            days = tuple((b.start.date() - a.start.date()).days for a, b in zip(eps, eps[1:]))
            result.append(RepairHistory(
                cluster_id=c.cluster_id, machine_id=mid, signal=eps[0].message or "", note=eps[0].note,
                episodes=eps, minutes=sum(e.minutes for e in eps), repeat_days=days,
                unconfirmed=sum(1 for e in eps if e.status == "needs_clarification"),
                links=tuple(links.get(f"{mid}/{c.cluster_id}", [])),
            ))
    return sorted(result, key=lambda r: (-len(r.episodes), -r.minutes))


def repair_histories(svc: AnalyticsService, session: Session, machine_id: str | None = None) -> list[RepairHistory]:
    return _repairs(svc, session, machine_id)


def repair_history_for_stop(svc: AnalyticsService, session: Session, key: ShiftKey,
                            record_id: str) -> RepairHistory | None:
    for history in _repairs(svc, session, key.machine_id):
        if any(e.shift_id == key.shift_id and e.stop_record_id == record_id for e in history.episodes):
            return history
    return None


def link_repairs(svc: AnalyticsService, session: Session, cluster_id: str, body: RepairLinkIn) -> RepairHistory | None:
    history = next((h for h in _repairs(svc, session, None) if h.cluster_id == cluster_id), None)
    if history is None:
        return None
    session.add(AuditLogRow(
        ts=datetime.now(timezone.utc), actor=body.actor, action="repair.link", entity="repair_link",
        entity_key=f"{history.machine_id}/{cluster_id}", before=None,
        after=body.model_dump() | {"episodes": [f"{e.shift_id}/{e.stop_record_id}" for e in history.episodes]},
    ))
    session.commit()
    return next(h for h in _repairs(svc, session, history.machine_id) if h.cluster_id == cluster_id)


# ---------- idea 08: compare two shifts ----------

@dataclass(frozen=True, slots=True)
class ShiftSide:
    key: ShiftKey
    product: str
    day: str
    ratios: Ratios
    stop_min: float
    stops: tuple[Episode, ...]
    slow_series: int
    slow_cycles: int


@dataclass(frozen=True, slots=True)
class ShiftComparison:
    a: ShiftSide
    b: ShiftSide
    result: Comparison


def _side(svc: AnalyticsService, session: Session, engine: EventEngine, key: ShiftKey, res: OEEResult) -> ShiftSide:
    agg = engine.get(key)
    stats = shift_service.cycles(agg).stats
    review = svc.review.shift_review(session, agg, use_llm=False)
    stops = tuple(
        Episode(
            machine_id=key.machine_id, shift_id=key.shift_id, stop_record_id=r.stop.record_id,
            day=agg.shift.start.date().isoformat(), start=r.stop.start, end=r.stop.end,
            minutes=r.stop.duration_s / 60, note=" ".join(n.comment for n in r.stop.notes),
            message=" ".join(m.text for m in r.stop.messages) or None, category=r.effective_category,
            status=r.status, shift_preliminary=res.coverage.preliminary,
        )
        for r in review.stops
    )
    return ShiftSide(key=key, product=agg.shift.product, day=agg.shift.start.date().isoformat(), ratios=res.ratios,
                     stop_min=res.times.stop_min, stops=stops, slow_series=len(stats.series), slow_cycles=stats.slow)


def compare_shifts(svc: AnalyticsService, session: Session, a: ShiftKey, b: ShiftKey) -> ShiftComparison | None:
    engine = shift_service.load_aggregates(session, [a, b])
    if engine.get(a) is None or engine.get(b) is None:
        return None
    ra, rb = compute_oee(engine.get(a)), compute_oee(engine.get(b))
    return ShiftComparison(
        a=_side(svc, session, engine, a, ra),
        b=_side(svc, session, engine, b, rb),
        result=compare(ra, rb, engine.get(a).shift.product, engine.get(b).shift.product),
    )
