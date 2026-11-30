"""Teaching the LLM from master decisions.

Для жюри: здесь ИИ учится у мастера. Каждое подтверждение или исправление сохраняется как пример,
в запрос к Gemini попадают самые похожие. Точность проверяется честно (каждая остановка — без своего
ответа) и показывается в «Журнале действий» → «Обучение ИИ».

Every confirmed or corrected decision is stored with the exact evidence the model saw
(`ai_training_examples`). For a new stop the most similar decisions are put into the prompt as worked
examples (in-context / few-shot learning), so a correction by the master changes how similar stops are
classified next time — no weights are changed, the API key is enough.

`evaluate` measures it honestly (leave-one-out: a stop is never shown its own answer) and compares the
offline model, the LLM without examples and the LLM with examples. `export_jsonl` writes the same data in
the Vertex AI supervised-tuning format for real fine-tuning when a Google Cloud project is available.

CLI (from backend/):  python -m app.ai.training stats | eval [--limit N] | export [path]
"""
from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai import local_model, rules
from app.ai.schema import LabeledExample, StopContext
from app.db.models import AITrainingExampleRow
from app.domain.categories import StopCategory

CORRECTION_BONUS = 0.15  # corrections carry the most information about where the model goes wrong


# ---------- storage ----------

def _find(session: Session, machine_id: str, shift_id: str, record_id: str) -> AITrainingExampleRow | None:
    return session.scalars(select(AITrainingExampleRow).filter_by(
        machine_id=machine_id, shift_id=shift_id, state_record_id=record_id)).first()


def record_example(session: Session, ctx: StopContext, category: str, ai_category: str | None,
                   comment: str | None, actor: str) -> None:
    row = _find(session, ctx.machine_id, ctx.shift_id, ctx.stop_record_id)
    if row is None:
        row = AITrainingExampleRow(machine_id=ctx.machine_id, shift_id=ctx.shift_id,
                                   state_record_id=ctx.stop_record_id)
        session.add(row)
    row.context_json = ctx.model_dump(mode="json")
    row.category = category
    row.corrected_from = ai_category if ai_category and ai_category != category else None
    row.comment = comment
    row.decided_by = actor
    row.updated_at = datetime.now(timezone.utc)


def remove_example(session: Session, machine_id: str, shift_id: str, record_id: str) -> None:
    row = _find(session, machine_id, shift_id, record_id)
    if row is not None:
        session.delete(row)


def _to_example(row: AITrainingExampleRow) -> LabeledExample:
    return LabeledExample(context=StopContext.model_validate(row.context_json), category=StopCategory(row.category),
                          corrected_from=row.corrected_from, comment=row.comment)


def all_examples(session: Session) -> list[LabeledExample]:
    rows = session.scalars(select(AITrainingExampleRow).order_by(AITrainingExampleRow.updated_at)).all()
    return [_to_example(r) for r in rows]


# ---------- retrieval ----------

def _text(ctx: StopContext) -> str:
    return " ".join([m.text for m in ctx.messages] + [n.comment for n in ctx.notes])


def similarity(a: StopContext, b: StopContext) -> float:
    fa, fb = local_model._features(_text(a)), local_model._features(_text(b))
    return len(fa & fb) / len(fa | fb) if fa and fb else 0.0


def _same_stop(a: StopContext, b: StopContext) -> bool:
    return (a.machine_id, a.shift_id, a.stop_record_id) == (b.machine_id, b.shift_id, b.stop_record_id)


def select_examples(pool: Sequence[LabeledExample], ctx: StopContext, k: int) -> list[LabeledExample]:
    """The k most similar decided stops, never the stop itself."""
    if k <= 0:
        return []
    scored = [(similarity(ex.context, ctx) + (CORRECTION_BONUS if ex.corrected_from else 0.0), i, ex)
              for i, ex in enumerate(pool) if not _same_stop(ex.context, ctx)]
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [ex for _, _, ex in scored[:k]]


# ---------- evaluation ----------

@dataclass
class VariantScore:
    name: str
    correct: int = 0
    total: int = 0
    errors: int = 0  # provider failures (counted as wrong)
    confusion: dict[str, dict[str, int]] = field(default_factory=dict)

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0

    def add(self, truth: str, predicted: str | None) -> None:
        self.total += 1
        self.correct += predicted == truth
        if predicted is None:
            self.errors += 1
        row = self.confusion.setdefault(truth, {})
        row[predicted or "ошибка"] = row.get(predicted or "ошибка", 0) + 1


@dataclass
class EvalReport:
    examples: int
    model: str
    k: int
    variants: list[VariantScore]
    rows: list[dict]
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        out = asdict(self)
        for v, src in zip(out["variants"], self.variants):
            v["accuracy"] = round(src.accuracy, 4)
        return out


def evaluate(examples: Sequence[LabeledExample], llm_classify: Callable | None, model: str, k: int,
             workers: int = 4) -> EvalReport:
    """Leave-one-out over master decisions: offline model vs LLM zero-shot vs LLM with k examples."""
    local = VariantScore("локальная модель")
    zero = VariantScore("Gemini без примеров")
    few = VariantScore(f"Gemini + {k} примеров мастера")

    def run(ex: LabeledExample) -> dict:
        row = {"stop": f"{ex.context.machine_id}/{ex.context.shift_id}/{ex.context.stop_record_id}",
               "truth": ex.category.value,
               "local": rules.classify(ex.context, local_model.classify_source).category.value}
        if llm_classify is not None:
            for key, shots in (("zero", []), ("few", select_examples(examples, ex.context, k))):
                try:
                    row[key] = llm_classify(ex.context, shots).category.value
                except Exception as exc:  # noqa: BLE001 — a failed call is a wrong answer, not a crash
                    row[key], row[f"{key}_error"] = None, str(exc)[:200]
        return row

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        rows = list(pool.map(run, examples))
    for row in rows:
        local.add(row["truth"], row["local"])
        if llm_classify is not None:
            zero.add(row["truth"], row["zero"])
            few.add(row["truth"], row["few"])
    variants = [local] + ([zero, few] if llm_classify is not None else [])
    return EvalReport(len(examples), model, k, variants, rows)


# ---------- export for real fine-tuning ----------

def export_jsonl(examples: Sequence[LabeledExample], system_prompt: str) -> str:
    """Vertex AI Gemini supervised-tuning format: one {systemInstruction, contents} object per line."""
    lines = []
    for ex in examples:
        answer = {
            "category": ex.category.value,
            "confidence": 1.0,
            "explanation": ex.comment or f"Решение мастера: «{ex.category.value}».",
            "message_reading": "; ".join(m.text for m in ex.context.messages),
            "note_reading": "; ".join(n.comment for n in ex.context.notes),
            "evidence_refs": sorted(ex.context.evidence_ids()),
            "needs_clarification": False,
            "clarification_question": None,
        }
        lines.append(json.dumps({
            "systemInstruction": {"role": "system", "parts": [{"text": system_prompt}]},
            "contents": [
                {"role": "user", "parts": [{"text": "Остановка для разбора (JSON):\n" + ex.context.model_dump_json()}]},
                {"role": "model", "parts": [{"text": json.dumps(answer, ensure_ascii=False)}]},
            ],
        }, ensure_ascii=False))
    return "\n".join(lines) + ("\n" if lines else "")


def stats(examples: Sequence[LabeledExample]) -> dict:
    return {
        "examples": len(examples),
        "corrected": sum(1 for e in examples if e.corrected_from),
        "by_category": dict(Counter(e.category.value for e in examples)),
    }


# ---------- CLI ----------

def _main(argv: list[str]) -> None:
    import argparse
    import sys

    from app.ai.llm import SYSTEM_PROMPT, OpenAICompatProvider
    from app.config import get_settings
    from app.db.session import init_db, make_engine, make_session_factory

    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    parser = argparse.ArgumentParser(prog="python -m app.ai.training")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("stats")
    ev = sub.add_parser("eval")
    ev.add_argument("--limit", type=int, default=0)
    ev.add_argument("--k", type=int, default=None)
    exp = sub.add_parser("export")
    exp.add_argument("path", nargs="?", default="training.jsonl")
    args = parser.parse_args(argv)

    settings = get_settings()
    engine = make_engine(settings.database_url)
    init_db(engine)
    with make_session_factory(engine)() as session:
        examples = all_examples(session)
    if args.cmd == "stats":
        print(json.dumps(stats(examples), ensure_ascii=False, indent=2))
    elif args.cmd == "export":
        with open(args.path, "w", encoding="utf-8") as fh:
            fh.write(export_jsonl(examples, SYSTEM_PROMPT))
        print(f"{len(examples)} примеров → {args.path}")
    else:
        if args.limit:
            examples = examples[: args.limit]
        llm = None
        if settings.llm_configured:
            llm = OpenAICompatProvider(settings.llm_base_url, settings.llm_api_key.get_secret_value(),  # type: ignore[union-attr]
                                       settings.llm_models, settings.llm_timeout_s).classify
        report = evaluate(examples, llm, settings.llm_model,
                          settings.llm_examples if args.k is None else args.k, workers=2)
        print(f"Решений мастера: {report.examples}")
        for v in report.variants:
            print(f"  {v.name:32} {v.correct}/{v.total} = {v.accuracy:.0%}" + (f"  (сбоев API: {v.errors})" if v.errors else ""))


if __name__ == "__main__":
    import sys

    _main(sys.argv[1:])
