"""SQLAlchemy 2 models.

Raw tables mirror the CSV files and use natural keys, so a re-import replaces
rows deterministically. master_decisions / ai_analyses reference stops by the
natural key (machine_id, shift_id, state_record_id) with no FK, so they survive
any re-import of source data.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, Float, Integer, String, Text, TypeDecorator, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class TzDateTime(TypeDecorator):
    """Timezone-aware datetime stored as ISO-8601 text (keeps the +05:00 offset)."""

    impl = String(40)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> str | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime cannot be stored")
        return value.isoformat()

    def process_result_value(self, value: str | None, dialect) -> datetime | None:
        return datetime.fromisoformat(value) if value is not None else None


class Base(DeclarativeBase):
    pass


class ShiftKeyMixin:
    machine_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    shift_id: Mapped[str] = mapped_column(String(32), primary_key=True)


# ---------- raw source tables ----------

class ShiftRow(ShiftKeyMixin, Base):
    __tablename__ = "shifts"
    product: Mapped[str] = mapped_column(String(120))
    start_ts: Mapped[datetime] = mapped_column(TzDateTime)
    end_ts: Mapped[datetime] = mapped_column(TzDateTime)
    planned_seconds: Mapped[int] = mapped_column(Integer)
    ideal_cycle_s: Mapped[float] = mapped_column(Float)
    active_cavities: Mapped[int] = mapped_column(Integer)
    target_good: Mapped[int] = mapped_column(Integer)


class PlannedBreakRow(ShiftKeyMixin, Base):
    __tablename__ = "planned_breaks"
    start_ts: Mapped[datetime] = mapped_column(TzDateTime, primary_key=True)
    end_ts: Mapped[datetime] = mapped_column(TzDateTime)


class StateRow(ShiftKeyMixin, Base):
    __tablename__ = "states"
    __table_args__ = (CheckConstraint("state IN ('RUN','STOP','BREAK','NO_SIGNAL')", name="ck_state"),)
    record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    start_ts: Mapped[datetime] = mapped_column(TzDateTime)
    end_ts: Mapped[datetime] = mapped_column(TzDateTime)
    state: Mapped[str] = mapped_column(String(16))


class MessageRow(ShiftKeyMixin, Base):
    __tablename__ = "messages"
    record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    ts: Mapped[datetime] = mapped_column(TzDateTime)
    message: Mapped[str] = mapped_column(Text)


class NoteRow(ShiftKeyMixin, Base):
    __tablename__ = "notes"
    record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    start_ts: Mapped[datetime] = mapped_column(TzDateTime)
    end_ts: Mapped[datetime] = mapped_column(TzDateTime)
    comment: Mapped[str] = mapped_column(Text)


class CycleRow(ShiftKeyMixin, Base):
    __tablename__ = "cycles"
    cycle_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    end_ts: Mapped[datetime] = mapped_column(TzDateTime)
    duration_s: Mapped[float] = mapped_column(Float)
    produced: Mapped[int] = mapped_column(Integer)


class QualityRow(ShiftKeyMixin, Base):
    __tablename__ = "quality"
    __table_args__ = (
        CheckConstraint("scope IN ('whole_shift','observed_cycles_only')", name="ck_scope"),
    )
    scope: Mapped[str] = mapped_column(String(32), primary_key=True)
    produced: Mapped[int] = mapped_column(Integer)
    rejected: Mapped[int] = mapped_column(Integer)


# ---------- derived ----------

class StopRow(ShiftKeyMixin, Base):
    """Derived from states/messages/notes by the matcher; fully recomputed on import."""

    __tablename__ = "stops"
    state_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    start_ts: Mapped[datetime] = mapped_column(TzDateTime)
    end_ts: Mapped[datetime | None] = mapped_column(TzDateTime, nullable=True)
    duration_s: Mapped[float] = mapped_column(Float)
    message_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    note_ids: Mapped[list[Any]] = mapped_column(JSON, default=list)
    match_status: Mapped[str] = mapped_column(String(16))


# ---------- user / AI state (never touched by re-import) ----------

class AIAnalysisRow(Base):
    __tablename__ = "ai_analyses"
    input_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    model: Mapped[str] = mapped_column(String(120), primary_key=True)
    prompt_version: Mapped[str] = mapped_column(String(16), primary_key=True)
    machine_id: Mapped[str] = mapped_column(String(32), index=True)
    shift_id: Mapped[str] = mapped_column(String(32), index=True)
    state_record_id: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(32))
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    latency_ms: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(TzDateTime)


class MasterDecisionRow(ShiftKeyMixin, Base):
    __tablename__ = "master_decisions"
    __table_args__ = (
        CheckConstraint(
            "category IN ('поломка','переналадка','ожидание сырья','иное')", name="ck_decision_category"
        ),
        CheckConstraint(
            "status IN ('confirmed','corrected','needs_clarification')", name="ck_decision_status"
        ),
    )
    state_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    category: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_category: Mapped[str | None] = mapped_column(String(32), nullable=True)
    ai_input_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_by: Mapped[str] = mapped_column(String(64), default="master")
    decided_at: Mapped[datetime] = mapped_column(TzDateTime)


class AITrainingExampleRow(ShiftKeyMixin, Base):
    """Master's confirmed/corrected decision plus the exact evidence the model saw — LLM training data."""
    __tablename__ = "ai_training_examples"
    state_record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    context_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    category: Mapped[str] = mapped_column(String(32))
    corrected_from: Mapped[str | None] = mapped_column(String(32), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str] = mapped_column(String(64), default="master")
    updated_at: Mapped[datetime] = mapped_column(TzDateTime)


class MaterialRequestRow(Base):
    __tablename__ = "material_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    machine_id: Mapped[str] = mapped_column(String(32))
    shift_id: Mapped[str] = mapped_column(String(32))
    state_record_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    material: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(32), default="requested")
    requested_at: Mapped[datetime] = mapped_column(TzDateTime)
    expected_at: Mapped[datetime | None] = mapped_column(TzDateTime, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(TzDateTime, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class AuditLogRow(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = mapped_column(TzDateTime)
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    entity: Mapped[str] = mapped_column(String(64))
    entity_key: Mapped[str] = mapped_column(String(200))
    before: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class ImportBatchRow(Base):
    __tablename__ = "import_batches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(500))
    started_at: Mapped[datetime] = mapped_column(TzDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(TzDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16))
    report: Mapped[dict[str, Any]] = mapped_column(JSON)


RAW_TABLE_MODELS = {
    "shifts": ShiftRow,
    "planned_breaks": PlannedBreakRow,
    "states": StateRow,
    "messages": MessageRow,
    "notes": NoteRow,
    "cycles": CycleRow,
    "quality": QualityRow,
}


class AccountRow(Base):
    __tablename__ = "accounts"
    username: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(32))
    password_hash: Mapped[str] = mapped_column(String(128))
    active: Mapped[bool] = mapped_column(default=True)


class LoginSessionRow(Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), index=True)
    demo_role: Mapped[str | None] = mapped_column(String(32))
    expires_at: Mapped[datetime] = mapped_column(TzDateTime, index=True)


class DispatchTaskRow(ShiftKeyMixin, Base):
    __tablename__ = "dispatch_tasks"
    record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    assignee_role: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(TzDateTime)


class MoldRow(Base):
    __tablename__ = "molds"
    code: Mapped[str] = mapped_column(String(64), primary_key=True)
    product: Mapped[str] = mapped_column(String(120))
    total_cavities: Mapped[int] = mapped_column(Integer)


class MoldSetupRow(Base):
    __tablename__ = "mold_setups"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    machine_id: Mapped[str] = mapped_column(String(32), index=True)
    shift_id: Mapped[str] = mapped_column(String(32))
    mold_code: Mapped[str] = mapped_column(String(64))
    active_cavities: Mapped[int] = mapped_column(Integer)
    effective_at: Mapped[datetime] = mapped_column(TzDateTime)
    source: Mapped[str] = mapped_column(String(120))
    actor: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("machine_id", "shift_id", "effective_at"),)


class MoldCountRow(Base):
    __tablename__ = "mold_counts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    setup_id: Mapped[int] = mapped_column(Integer, index=True)
    cycles: Mapped[int] = mapped_column(Integer)
    expected: Mapped[int] = mapped_column(Integer)
    actual: Mapped[int] = mapped_column(Integer)
    measured_at: Mapped[datetime] = mapped_column(TzDateTime)
    source: Mapped[str] = mapped_column(String(120))
    actor: Mapped[str] = mapped_column(String(64))


class ChangeoverRow(ShiftKeyMixin, Base):
    __tablename__ = "changeovers"
    record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_good_at: Mapped[datetime] = mapped_column(TzDateTime)
    first_cycle_at: Mapped[datetime] = mapped_column(TzDateTime)
    first_accepted_at: Mapped[datetime | None] = mapped_column(TzDateTime)
    configured_by: Mapped[str] = mapped_column(String(64))
    accepted_by: Mapped[str | None] = mapped_column(String(64))


class QualityObservationRow(Base):
    __tablename__ = "quality_observations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    machine_id: Mapped[str] = mapped_column(String(32), index=True)
    shift_id: Mapped[str] = mapped_column(String(32))
    observed_at: Mapped[datetime] = mapped_column(TzDateTime)
    material_lot: Mapped[str] = mapped_column(String(64))
    mold_code: Mapped[str | None] = mapped_column(String(64))
    cavity: Mapped[int | None] = mapped_column(Integer)
    cycle_no: Mapped[int | None] = mapped_column(Integer)
    rejected: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(500))
    actor: Mapped[str] = mapped_column(String(64))
