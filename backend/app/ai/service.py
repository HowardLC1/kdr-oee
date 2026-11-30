"""AIService: cache → LLM (if configured) → offline text model, plus guardrails."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import local_model, rules
from app.ai.llm import LLMError, OpenAICompatProvider
from app.ai.schema import PROMPT_VERSION, AnalysisResult, StopClassification, StopContext
from app.config import Settings
from app.db.models import AIAnalysisRow

log = logging.getLogger(__name__)

LOCAL_MODEL = "char-ngram-nb-v1"


class AIService:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        self._settings = settings
        self._llm: OpenAICompatProvider | None = None
        if settings.llm_configured:
            self._llm = OpenAICompatProvider(
                base_url=settings.llm_base_url,
                api_key=settings.llm_api_key.get_secret_value(),  # type: ignore[union-attr]
                model=settings.llm_model,
                timeout_s=settings.llm_timeout_s,
                transport=transport,
            )

    @property
    def provider(self) -> str:
        return "llm" if self._llm else "local"

    @property
    def model(self) -> str:
        return self._llm.model if self._llm else LOCAL_MODEL

    # ---------- cache ----------

    def cached(self, session: Session, ctx: StopContext) -> AnalysisResult | None:
        """Best cached analysis for this exact input: prefer the active model, then any LLM, then the local model."""
        rows = session.scalars(
            select(AIAnalysisRow).where(
                AIAnalysisRow.input_hash == ctx.input_hash(), AIAnalysisRow.prompt_version == PROMPT_VERSION
            )
        ).all()
        rows = [row for row in rows if row.provider != "rules"]
        if not rows:
            return None
        rank = lambda r: (r.model == self.model, r.provider == "llm", r.created_at)  # noqa: E731
        return self._from_row(max(rows, key=rank), cached=True)

    def _from_row(self, row: AIAnalysisRow, cached: bool) -> AnalysisResult:
        payload = dict(row.result_json)
        return AnalysisResult(
            stop_record_id=row.state_record_id,
            provider=row.provider,  # type: ignore[arg-type]
            model=row.model,
            latency_ms=row.latency_ms,
            cached=cached,
            input_hash=row.input_hash,
            created_at=row.created_at.isoformat(),
            classification=StopClassification.model_validate(payload["classification"]),
            guardrails=payload.get("guardrails", []),
            fallback_reason=payload.get("fallback_reason"),
        )

    def _store(self, session: Session, ctx: StopContext, result: AnalysisResult) -> None:
        key = (result.input_hash, result.model, PROMPT_VERSION)
        row = session.get(AIAnalysisRow, key)
        payload = {
            "classification": result.classification.model_dump(mode="json"),
            "guardrails": result.guardrails,
            "fallback_reason": result.fallback_reason,
        }
        if row is None:
            row = AIAnalysisRow(input_hash=result.input_hash, model=result.model, prompt_version=PROMPT_VERSION)
            session.add(row)
        row.machine_id, row.shift_id, row.state_record_id = ctx.machine_id, ctx.shift_id, ctx.stop_record_id
        row.provider = result.provider
        row.result_json = payload
        row.latency_ms = result.latency_ms
        row.created_at = datetime.fromisoformat(result.created_at)

    # ---------- classification ----------

    def _guard(self, ctx: StopContext, cls: StopClassification) -> tuple[StopClassification, list[str]]:
        applied: list[str] = []
        allowed = ctx.evidence_ids()
        refs = [r for r in cls.evidence_refs if r in allowed]
        if refs != cls.evidence_refs:
            applied.append("evidence_refs отфильтрованы до реальных записей")
        if not refs:
            refs = sorted(allowed)
        if rules.has_source_conflict(ctx) and not cls.needs_clarification:
            applied.append("источники противоречат друг другу — требуется уточнение")
            rule_view = rules.classify(ctx)
            cls = cls.model_copy(update={
                "needs_clarification": True,
                "clarification_question": cls.clarification_question or rule_view.clarification_question,
                "confidence": min(cls.confidence, 0.5),
            })
        return cls.model_copy(update={"evidence_refs": refs}), applied

    def _run_local(self, ctx: StopContext, fallback_reason: str | None = None) -> AnalysisResult:
        started = time.perf_counter()
        cls, guardrails = self._guard(ctx, rules.classify(ctx, local_model.classify_source))
        return AnalysisResult(
            stop_record_id=ctx.stop_record_id,
            provider="local",
            model=LOCAL_MODEL,
            guardrails=guardrails,
            latency_ms=int((time.perf_counter() - started) * 1000),
            cached=False,
            input_hash=ctx.input_hash(),
            created_at=datetime.now(timezone.utc).isoformat(),
            classification=cls,
            fallback_reason=fallback_reason,
        )

    def analyze(self, session: Session, ctx: StopContext, *, force: bool = False,
                use_llm: bool = True) -> AnalysisResult:
        if not force:
            hit = self.cached(session, ctx)
            if hit is not None and (hit.provider == "llm" or not (use_llm and self._llm)):
                return hit

        result: AnalysisResult
        if use_llm and self._llm is not None:
            started = time.perf_counter()
            try:
                cls, guardrails = self._guard(ctx, self._llm.classify(ctx))
                result = AnalysisResult(
                    stop_record_id=ctx.stop_record_id,
                    provider="llm",
                    model=self._llm.model,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    cached=False,
                    input_hash=ctx.input_hash(),
                    created_at=datetime.now(timezone.utc).isoformat(),
                    classification=cls,
                    guardrails=guardrails,
                )
            except (LLMError, httpx.HTTPError) as exc:
                log.warning("LLM failed for %s: %s — using local model", ctx.stop_record_id, exc)
                result = self._run_local(ctx, fallback_reason=f"LLM недоступна: {exc}"[:300])
        else:
            result = self._run_local(ctx)

        self._store(session, ctx, result)
        return result
