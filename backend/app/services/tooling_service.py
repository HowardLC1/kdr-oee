"""Mold passport, independent count and first accepted piece workflows."""
from dataclasses import dataclass
from datetime import datetime, timezone

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import (ChangeoverRow, CycleRow, MoldCountRow, MoldRow, MoldSetupRow,
                           QualityObservationRow, QualityRow, ShiftRow, StateRow)
from app.domain.records import MachineState, QualityScope, ShiftKey
from app.services.workflow import WorkflowError, audit


class View(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Mold(View):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    product: str = Field(min_length=1, max_length=120)
    total_cavities: int = Field(ge=1, le=256)


class SetupIn(View):
    mold_code: str = Field(max_length=64)
    active_cavities: int = Field(ge=1, le=256)
    effective_at: AwareDatetime
    source: str = Field(min_length=1, max_length=120)


class Setup(SetupIn):
    id: int
    machine_id: str
    shift_id: str
    actor: str


class CountIn(View):
    setup_id: int
    cycles: int = Field(ge=1, le=100_000)
    actual: int = Field(ge=0, le=25_600_000)
    measured_at: AwareDatetime
    source: str = Field(min_length=1, max_length=120)


class Count(CountIn):
    id: int
    expected: int
    actor: str


class ChangeoverIn(View):
    last_good_at: AwareDatetime
    first_cycle_at: AwareDatetime


class AcceptanceIn(View):
    first_accepted_at: AwareDatetime


class Changeover(ChangeoverIn):
    record_id: str
    first_accepted_at: datetime | None
    configured_by: str
    accepted_by: str | None
    setup_minutes: float
    wait_quality_minutes: float | None
    total_minutes: float | None

    @classmethod
    def from_row(cls, row: ChangeoverRow) -> "Changeover":
        first = row.first_accepted_at
        return cls(record_id=row.record_id, last_good_at=row.last_good_at, first_cycle_at=row.first_cycle_at,
                   first_accepted_at=first, configured_by=row.configured_by, accepted_by=row.accepted_by,
                   setup_minutes=(row.first_cycle_at - row.last_good_at).total_seconds() / 60,
                   wait_quality_minutes=(first - row.first_cycle_at).total_seconds() / 60 if first else None,
                   total_minutes=(first - row.last_good_at).total_seconds() / 60 if first else None)


class QualitySummaryIn(View):
    produced: int = Field(ge=0, le=10_000_000)
    rejected: int = Field(ge=0, le=10_000_000)
    scope: QualityScope
    source: str = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def ensure_totals(self):
        if self.rejected > self.produced:
            raise ValueError("Брак не может превышать выпуск")
        return self


class QualitySummary(View):
    produced: int
    rejected: int
    scope: QualityScope


class DefectIn(View):
    observed_at: AwareDatetime
    material_lot: str = Field(min_length=1, max_length=64)
    mold_code: str | None = Field(default=None, max_length=64)
    cavity: int | None = Field(default=None, ge=1, le=256)
    cycle_no: int | None = Field(default=None, ge=1)
    rejected: int = Field(ge=1, le=1_000_000)
    note: str = Field(default="", max_length=500)


class Defect(DefectIn):
    id: int
    actor: str


@dataclass(frozen=True, slots=True)
class StopOption:
    record_id: str
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class Workbench:
    product: str
    shift_start: datetime
    ideal_cycle_s: float
    declared_cavities: int
    molds: list[Mold]
    setups: list[Setup]
    counts: list[Count]
    stops: list[StopOption]
    changeovers: list[Changeover]
    defects: list[Defect]
    quality: list[QualitySummary]


def _shift(db: Session, key: ShiftKey) -> ShiftRow:
    shift = db.get(ShiftRow, (key.machine_id, key.shift_id))
    if not shift:
        raise WorkflowError(404, "Смена не найдена")
    return shift


def _time_in_shift(shift: ShiftRow, value: datetime) -> datetime:
    if not shift.start_ts <= value <= shift.end_ts:
        raise WorkflowError(422, "Время должно попадать в границы смены")
    return value.astimezone(shift.start_ts.tzinfo)


def _for_shift(model, key: ShiftKey):
    return select(model).where(model.machine_id == key.machine_id, model.shift_id == key.shift_id)


def read(db: Session, key: ShiftKey) -> Workbench:
    shift = _shift(db, key)
    setups = [Setup.model_validate(s) for s in db.scalars(_for_shift(MoldSetupRow, key).order_by(MoldSetupRow.effective_at))]
    counts = db.scalars(select(MoldCountRow).where(MoldCountRow.setup_id.in_([s.id for s in setups]))
                        .order_by(MoldCountRow.measured_at)).all() if setups else []
    stops = db.scalars(_for_shift(StateRow, key).where(StateRow.state == MachineState.STOP)
                      .order_by(StateRow.start_ts))
    return Workbench(
        shift.product, shift.start_ts, shift.ideal_cycle_s, shift.active_cavities,
        [Mold.model_validate(row) for row in db.scalars(select(MoldRow).order_by(MoldRow.code))],
        setups, [Count.model_validate(row) for row in counts],
        [StopOption(row.record_id, row.start_ts, row.end_ts) for row in stops],
        [Changeover.from_row(row) for row in db.scalars(_for_shift(ChangeoverRow, key).order_by(ChangeoverRow.last_good_at))],
        [Defect.model_validate(row) for row in db.scalars(_for_shift(QualityObservationRow, key)
                                                         .order_by(QualityObservationRow.observed_at.desc()))],
        [QualitySummary.model_validate(row) for row in db.scalars(_for_shift(QualityRow, key))],
    )


def _write(db: Session, row, actor: str, action: str, key: str, body: BaseModel,
           conflict: str = "Такая запись уже существует") -> None:
    db.add(row)
    audit(db, actor, action, key, body.model_dump(mode="json"))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise WorkflowError(409, conflict) from exc


def add_mold(db: Session, body: Mold, actor: str) -> Mold:
    _write(db, MoldRow(**body.model_dump()), actor, "tooling.mold", body.code, body)
    return body


def add_setup(db: Session, key: ShiftKey, body: SetupIn, actor: str) -> Setup:
    shift = _shift(db, key)
    mold = db.get(MoldRow, body.mold_code)
    if mold is None or mold.product.strip().casefold() != shift.product.strip().casefold():
        raise WorkflowError(422, "Выберите зарегистрированную форму для изделия этой смены")
    if body.active_cavities > mold.total_cavities:
        raise WorkflowError(422, "Число рабочих гнёзд превышает паспортное")
    effective = _time_in_shift(shift, body.effective_at)
    row = MoldSetupRow(machine_id=key.machine_id, shift_id=key.shift_id, actor=actor,
                       **body.model_copy(update={"effective_at": effective}).model_dump())
    _write(db, row, actor, "tooling.setup", str(key), body, "На это время уже подтверждена конфигурация")
    return Setup.model_validate(row)


def add_count(db: Session, key: ShiftKey, body: CountIn, actor: str) -> Count:
    shift = _shift(db, key)
    setup = db.get(MoldSetupRow, body.setup_id)
    if not setup or (setup.machine_id, setup.shift_id) != (key.machine_id, key.shift_id):
        raise WorkflowError(404, "Конфигурация не найдена")
    measured = _time_in_shift(shift, body.measured_at)
    later = db.scalar(_for_shift(MoldSetupRow, key).where(MoldSetupRow.effective_at > setup.effective_at,
                                                        MoldSetupRow.effective_at <= measured).limit(1))
    if measured < setup.effective_at or later is not None:
        raise WorkflowError(422, "Выберите конфигурацию, действовавшую на момент сверки")
    row = MoldCountRow(expected=body.cycles * setup.active_cavities, actor=actor,
                       **body.model_copy(update={"measured_at": measured}).model_dump())
    _write(db, row, actor, "tooling.count", str(key), body)
    return Count.model_validate(row)


def add_changeover(db: Session, key: ShiftKey, record: str, body: ChangeoverIn, actor: str) -> Changeover:
    shift = _shift(db, key)
    identity = {"machine_id": key.machine_id, "shift_id": key.shift_id, "record_id": record}
    stop = db.get(StateRow, identity)
    if not stop or stop.state != MachineState.STOP:
        raise WorkflowError(404, "Остановка не найдена")
    # The final good piece of the preceding order may belong to an earlier shift.
    last, first = body.last_good_at, _time_in_shift(shift, body.first_cycle_at)
    if not last <= stop.start_ts <= stop.end_ts <= first:
        raise WorkflowError(422, "Укажите последнюю годную до остановки и первый цикл после неё")
    row = ChangeoverRow(machine_id=key.machine_id, shift_id=key.shift_id, record_id=record,
                        last_good_at=last, first_cycle_at=first, configured_by=actor)
    _write(db, row, actor, "tooling.changeover", f"{key}/{record}", body)
    return Changeover.from_row(row)


def accept(db: Session, key: ShiftKey, record: str, body: AcceptanceIn, actor: str) -> Changeover:
    shift = _shift(db, key)
    row = db.get(ChangeoverRow, {"machine_id": key.machine_id, "shift_id": key.shift_id, "record_id": record})
    if not row:
        raise WorkflowError(404, "Переналадка не зарегистрирована")
    first = _time_in_shift(shift, body.first_accepted_at)
    if first < row.first_cycle_at:
        raise WorkflowError(422, "Приёмка должна быть после первого цикла")
    updated = db.execute(update(ChangeoverRow).where(
        ChangeoverRow.machine_id == key.machine_id, ChangeoverRow.shift_id == key.shift_id,
        ChangeoverRow.record_id == record, ChangeoverRow.first_accepted_at.is_(None),
    ).values(first_accepted_at=first, accepted_by=actor))
    if updated.rowcount != 1:
        raise WorkflowError(409, "Первая годная деталь уже принята")
    audit(db, actor, "quality.accept", f"{key}/{record}", body.model_dump(mode="json"))
    db.commit()
    db.refresh(row)
    return Changeover.from_row(row)


def add_defect(db: Session, key: ShiftKey, body: DefectIn, actor: str) -> Defect:
    shift = _shift(db, key)
    at = _time_in_shift(shift, body.observed_at)
    if body.cycle_no is not None:
        cycle = db.get(CycleRow, {"machine_id": key.machine_id, "shift_id": key.shift_id, "cycle_no": body.cycle_no})
        if not cycle or cycle.end_ts > at:
            raise WorkflowError(422, "На момент обнаружения цикл должен существовать и быть завершён")
    if body.mold_code:
        mold = db.get(MoldRow, body.mold_code)
        if not mold or mold.product.casefold() != shift.product.casefold() or (body.cavity or 0) > mold.total_cavities:
            raise WorkflowError(422, "Проверьте изделие, код формы и номер гнезда")
    elif body.cavity is not None:
        raise WorkflowError(422, "Для номера гнезда укажите форму")
    row = QualityObservationRow(machine_id=key.machine_id, shift_id=key.shift_id, actor=actor,
                                **body.model_copy(update={"observed_at": at}).model_dump())
    _write(db, row, actor, "quality.defect", str(key), body)
    return Defect.model_validate(row)


def confirmed_cavities(db: Session, key: ShiftKey) -> list[tuple[datetime, int]]:
    rows = db.scalars(_for_shift(MoldSetupRow, key).order_by(MoldSetupRow.effective_at))
    return [(row.effective_at, row.active_cavities) for row in rows]
