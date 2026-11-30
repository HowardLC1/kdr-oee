# KDR OEE — AI Industry Hackathon, кейс 2 (Raduga KDR / Арида)

Прототип «Почему станок не выполнил план?»: разбор смены термопластавтомата (ТПА),
OEE и его составляющие, причина остановки по сообщению станка и заметке мастера (ИИ),
решение мастера, live-эмулятор смены S01. Условие: `KDR_OEE_Teams/KDR_OEE_Hackathon.pdf`,
идеи и сценарий защиты: `KDR_OEE_idei_dlya_komandy.pdf`.

## Стек и запуск
- `backend/` — FastAPI + SQLAlchemy 2 + SQLite, Python 3.12, venv в `backend/.venv`.
- `frontend/` — React 19 + Vite + TS + TanStack Query + ECharts. Vite проксирует `/api` → :8000.
- `run.ps1` — запуск обоих; `check.ps1` — pytest + `npm run build` + e2e (`-SkipE2E` чтобы пропустить).
- E2E: `cd frontend && npm run e2e` — Playwright, channel chrome, сам поднимает backend :8777 (temp SQLite) и Vite :5177.
- Тесты: `cd backend && .venv/Scripts/python -m pytest`.
- LLM: OpenAI-совместимый API, переменные `OEE_LLM_BASE_URL / OEE_LLM_API_KEY / OEE_LLM_MODEL`
  в `backend/.env` или в файле вне репо по пути `OEE_ENV_FILE`. Ключ никогда не коммитить.
  Без ключа работает rule-based провайдер.
- Gemini: `OEE_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai`, `OEE_LLM_FALLBACK_MODELS` при 429/503.
  Обучение: решения мастера → `ai_training_examples` → few-shot в промпте (`ai/training.py`, `OEE_LLM_EXAMPLES`);
  оценка leave-one-out `python -m app.ai.training eval`, API `/api/ai/training[/evaluate|/export]`.
- Node 24: Vite слушает `localhost` (IPv6) — открывать `http://localhost:5173`.

## Архитектура (не нарушать)
- `app/domain` — чистая логика без I/O. `app/engine` — EventEngine + `dataset_to_events`.
  **И CSV-импорт, и эмулятор проходят через один поток DomainEvent → EventEngine**;
  расчёты делаются только из ShiftAggregate (`compute_oee`, `match_stops`, `analyze_cycles`).
- Порядок событий: `(ts, EventKind, seq)`; при равном ts: Cycle < StateEnded < StateStarted < Message < Note.
- Импорт идемпотентный: raw-таблицы затронутых смен заменяются, `stops` пересчитываются,
  `master_decisions` / `ai_analyses` не трогаются (ключ — machine_id, shift_id, state_record_id, без FK).
- UI берёт все числа из API, ничего не пересчитывает сам.
- ИИ (`app/ai`): кэш `ai_analyses` (ключ sha256 контекста + model + PROMPT_VERSION) → LLM → `rules.py`.
  Guardrail: если правило видит конфликт сообщения и заметки, `needs_clarification` ставится при любом провайдере.
  Меняешь тексты/логику правил — подними `RULES_MODEL` в `ai/service.py`, иначе отдаётся старый кэш.
- Минуты по причинам: решение мастера > предложение ИИ; «требует уточнения» — отдельная корзина; сумма = STOP.
- Эмулятор (`app/live`): EmulatorSession держит свой EventEngine и проигрывает те же DomainEvent
  в виртуальном времени (тик 0.2 с × speed). Снимок = compute_oee/match_stops/forecast на virtual_now.
  Заметка доступна в момент её end, итог ОТК — при ShiftClosed. SSE: `GET /api/live/sessions/{id}/stream`.
  Прогноз (`domain/forecast.py`): темп = выпуск / RUN-мин, предел = 60 / (ideal/cav); перерывы вычитаются.
- Загрузка CSV: `POST /api/imports?dry_run=` (multipart, таблица по имени файла, одноимённые файлы
  из разных папок склеиваются). dry_run прогоняет тот же импорт в транзакции и откатывает; отчёт содержит
  ошибки по строкам, изменения смен «до → после», сохранённые и осиротевшие решения мастера.
- Идея 05 `analytics/repairs.py`: эпизоды с сигналом неисправности (rules → поломка), кластер по «сообщение | заметка»
  (порог 0.75); связь «тот же узел / № заявки» хранится в audit_log (entity=repair_link).
- Идея 08 `analytics/compare.py`: вклад = потери A − потери B (остановки+нет связи, скорость, брак) из водопада.
- Идея 10 `services/coverage_service.py`: запросы сверки в audit_log (entity=coverage_check); закрываются импортом
  подтверждённых данных; версии отчёта — из `import_batches.report.changes`.
- Палитры графиков проверены валидатором dataviz (`frontend/src/theme.ts`); не менять цвета без перепроверки.

## Реальная схема данных (проверено)
UTF-8 с BOM, запятая, время ISO-8601 с `+05:00`, интервалы `[start, end)`. Соединять по `machine_id, shift_id`.

| Файл | Колонки | Ключ |
|---|---|---|
| shifts | machine_id, shift_id, product, start, end, planned_seconds, ideal_cycle_s, active_cavities, target_good | (m, s) |
| planned_breaks | machine_id, shift_id, start, end — **нет record_id** | (m, s, start) |
| states | machine_id, shift_id, record_id, start, end, state ∈ RUN/STOP/BREAK/NO_SIGNAL | (m, s, record_id) |
| messages | machine_id, shift_id, record_id, time, message | (m, s, record_id) |
| notes | machine_id, shift_id, record_id, start, end, comment | (m, s, record_id) |
| cycles | machine_id, shift_id, cycle_no, end, duration_s, produced | (m, s, cycle_no) |
| quality | machine_id, shift_id, scope ∈ whole_shift/observed_cycles_only, produced, rejected — **нет record_id** | (m, s, scope) |

- `planned_seconds` уже без перерыва (27000 = 450 мин). Сообщение приходит через ~7 с после начала STOP,
  заметка начинается через ~1 мин и заканчивается вместе со STOP.
- Сообщение относится к STOP, если `time ∈ [start, end)`; заметка — если интервалы пересекаются.
- Медленный цикл: `duration_s > ideal_cycle_s` (в S06 есть циклы по 33 с, не только 32).
- TPA-01 — «Корпус», 2 гнезда × 30 с; TPA-02 — «Крышка», 4 гнезда × 24 с.

## Формулы
A = RUN / (planned − NO_SIGNAL); P = produced × (ideal_cycle_s / cavities) / RUN; Q = good / produced;
OEE = A·P·Q. Водопад в изделиях: max = planned / (ideal/cav) → −NO_SIGNAL → −STOP → −скорость → выпуск → −брак → годные.

## Контрольные числа (зафиксированы golden-тестами, не ломать)
- **S01 TPA-01**: planned 450, RUN 400, STOP 50 (09:40–10:10 = 30, 14:00–14:20 = 20), перерыв 11:50–12:20.
  A 88,89 %, P 90 % (1440 × 15 с = 21 600 с / 24 000 с), Q 95 % (1368/1440), **OEE 76 %**.
  План 1500, годные 1368, брак 72, недовыпуск 132; водопад 1800 → 1600 → 1440 → 1368.
  Остановка 09:40: «падение давления в контуре» + «Устранили течь…» → поломка. Демо: перевести в «иное»
  → 30 мин «иное» + 20 мин «ожидание сырья», итого 50 мин, OEE 76 %.
  К 14:00 выпущено 1080 шт. (300 мин RUN); пуск 14:10 → предел 1520, 14:20 → 1480 (−40).
  Медленные серии: циклы 88–147, 265–324, 439–498, 619–678 (40 с вместо 30), −160 шт.; первая 08:43:30–09:23:30.
- **S04** 13:38–13:58: «защита гидронасоса» vs «ожидание материала, связь с аварией не подтверждена» → конфликт, «Требует уточнения» (то же в S06 09:40, S10 13:48).
- **S10 TPA-02**: NO_SIGNAL 12:08–13:48 (100 мин), RUN 312, STOP 38, покрытие 350/450 = 77,8 %,
  quality `observed_cycles_only` 2836/79 → 2757 годных, диапазон 2757–3757, статус «Предварительно».
- Годные: S01 1368, S02 3535, S03 1447, S04 3732, S05 1370, S06 3675, S07 1437, S08 3649, S09 1438, S10 2757.
- Идея 02 (гранула): S01 20 + S03 25 + S07 20 + S09 30 = 95 мин.
- Идея 04 («пересчёт тары», TPA-02): S02 32 + S04 8 + S08 32 + S10 18 = 90 из 189 мин = 47,6 %.
- Идея 05 (давление + течь, TPA-01): S01 30 + S05 32 + S07 25 = 87 мин.
- Идея 06: Корпус S03 1500/1447 = −53, Крышка S04 3650/3732 = +82, день 5150/5179 = +29.
- Идея 08: S01 vs S05 — остановки 200→248 (−48), скорость 160→134 (+26), брак 72→48 (+24) = +2.
- Идея 12 (смена формы): S02 18 + S06 15 + S08 8 = 41 мин.

## Этапы
Ф0 каркас ✅ · Ф1 импорт/OEE ✅ · Ф2 «Разбор смены» + ИИ + решение мастера ✅ · Ф3 эмулятор + SSE + прогноз ✅ ·
Ф4 аналитика 04/06(+07) ✅ · Ф5 пилот + тур ✅ · Ф6 загрузка CSV ✅ · Ф7 идеи 05/08/10 ✅ · Ф8 Playwright ✅.
Не резать: Ф1, Ф2, golden-тесты, кэш и fallback ИИ.
