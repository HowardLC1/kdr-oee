# Схема базы данных KDR OEE

Источник правды — модели SQLAlchemy в [`backend/app/db/models.py`](../backend/app/db/models.py); таблицы создаются из них при старте (`Base.metadata.create_all` в `backend/app/db/session.py`). СУБД — SQLite (файл `backend/data/oee.db`, путь задаёт `OEE_DATABASE_URL`).

## Как устроены связи

Все производственные данные привязаны к **смене станка** — паре `machine_id + shift_id` (так же связаны таблицы в CSV кейса). Внутри смены запись определяет её естественный ключ: `record_id` для состояний, сообщений и заметок, `cycle_no` для циклов, `scope` для сводки ОТК.

Связи между таблицами **логические, без внешних ключей (FK)** — это осознанное решение:

- **Сырые данные перезаписываются при импорте.** Повторная загрузка CSV или исправленная выгрузка со шлюза удаляет и заново вставляет строки смены. С FK удаление остановки каскадом стёрло бы решение мастера или разбор ИИ.
- **Данные людей переживают переимпорт.** Решения мастера, примеры для обучения ИИ, задачи и заявки ссылаются на остановку по тем же полям (`machine_id, shift_id, record_id`) и после загрузки снова находят её. Если остановка исчезла, импорт показывает «осиротевшие» решения в отчёте, а не теряет их молча.
- **Время хранится как текст ISO-8601 со смещением** (`2026-11-01T09:40:00+05:00`, тип `TzDateTime`) — без потери часового пояса цеха.

## Диаграмма

```mermaid
erDiagram
    shifts ||--o{ planned_breaks : "machine_id, shift_id"
    shifts ||--o{ states : "machine_id, shift_id"
    shifts ||--o{ messages : "machine_id, shift_id"
    shifts ||--o{ notes : "machine_id, shift_id"
    shifts ||--o{ cycles : "machine_id, shift_id"
    shifts ||--o{ quality : "machine_id, shift_id"
    states ||--o| stops : "STOP → state_record_id"
    stops ||--o| master_decisions : "state_record_id"
    stops ||--o| ai_training_examples : "state_record_id"
    stops ||--o{ ai_analyses : "state_record_id (+ хеш входа)"
    stops ||--o| dispatch_tasks : "record_id"
    stops ||--o| changeovers : "record_id"
    shifts ||--o{ material_requests : "machine_id, shift_id"
    shifts ||--o{ mold_setups : "machine_id, shift_id"
    molds ||--o{ mold_setups : "code = mold_code"
    mold_setups ||--o{ mold_counts : "id = setup_id"
    shifts ||--o{ quality_observations : "machine_id, shift_id"
    accounts ||--o{ login_sessions : "username"

    shifts {
        string machine_id PK
        string shift_id PK
        string product
        datetime start_ts
        datetime end_ts
        int planned_seconds
        float ideal_cycle_s
        int active_cavities
        int target_good
    }
    states {
        string machine_id PK
        string shift_id PK
        string record_id PK
        datetime start_ts
        datetime end_ts
        string state "RUN | STOP | BREAK | NO_SIGNAL"
    }
    messages {
        string machine_id PK
        string shift_id PK
        string record_id PK
        datetime ts
        text message
    }
    notes {
        string machine_id PK
        string shift_id PK
        string record_id PK
        datetime start_ts
        datetime end_ts
        text comment
    }
    cycles {
        string machine_id PK
        string shift_id PK
        int cycle_no PK
        datetime end_ts
        float duration_s
        int produced
    }
    quality {
        string machine_id PK
        string shift_id PK
        string scope PK "whole_shift | observed_cycles_only"
        int produced
        int rejected
    }
    planned_breaks {
        string machine_id PK
        string shift_id PK
        datetime start_ts PK
        datetime end_ts
    }
    stops {
        string machine_id PK
        string shift_id PK
        string state_record_id PK
        datetime start_ts
        datetime end_ts
        float duration_s
        json message_ids
        json note_ids
        string match_status
    }
    master_decisions {
        string machine_id PK
        string shift_id PK
        string state_record_id PK
        string category
        string status
        text comment
        string ai_category
        string decided_by
        datetime decided_at
    }
    ai_analyses {
        string input_hash PK
        string model PK
        string prompt_version PK
        string machine_id
        string shift_id
        string state_record_id
        string provider
        json result_json
        int latency_ms
    }
    ai_training_examples {
        string machine_id PK
        string shift_id PK
        string state_record_id PK
        json context_json
        string category
        string corrected_from
        text comment
    }
```

## Таблицы

### Сырые данные — из CSV, шлюза станка и формы ОТК

Перезаписываются импортом (`backend/app/services/import_service.py`): режим `replace` заменяет таблицу смены целиком, режим `append` дописывает по ключу.

| Таблица | Ключ | Что хранит |
| --- | --- | --- |
| `shifts` | machine_id, shift_id | Сменное задание: изделие, границы смены, плановое время без перерыва (`planned_seconds`), норматив цикла (`ideal_cycle_s`), число гнёзд, план годных (`target_good`) |
| `planned_breaks` | + start_ts | Плановые перерывы |
| `states` | + record_id | Журнал состояний станка: `RUN` работа, `STOP` остановка, `BREAK` перерыв, `NO_SIGNAL` нет связи |
| `messages` | + record_id | Сообщения контроллера (время и текст) |
| `notes` | + record_id | Заметки мастера (интервал и текст) |
| `cycles` | + cycle_no | Завершённые циклы: время окончания, длительность, выпущено штук |
| `quality` | + scope | Сводка ОТК: выпуск и брак за всю смену (`whole_shift`) или только по наблюдаемым циклам (`observed_cycles_only`) |

### Производные — пересчитываются при каждом импорте

| Таблица | Ключ | Что хранит |
| --- | --- | --- |
| `stops` | machine_id, shift_id, state_record_id | Остановка = интервал `STOP` из `states` + сопоставленные сообщения (время внутри интервала) и заметки (пересечение интервалов). Строит `backend/app/domain/matcher.py` |

### Работа людей и ИИ — импорт их не трогает

| Таблица | Ключ | Что хранит |
| --- | --- | --- |
| `master_decisions` | machine_id, shift_id, state_record_id | Решение мастера по причине остановки (подтвердил / исправил / нужна ясность) и что предлагал ИИ |
| `ai_analyses` | input_hash, model, prompt_version | Кэш ответов модели: хеш входных записей + модель + версия промпта → классификация, время ответа, сколько примеров учтено |
| `ai_training_examples` | machine_id, shift_id, state_record_id | Обучающие примеры для ИИ: решение мастера вместе с записями, которые видела модель |
| `dispatch_tasks` | machine_id, shift_id, record_id | Задача службе по остановке: кому, статус (назначена → принята → закрыта) |
| `material_requests` | id | Заявка на сырьё: когда запрошено, ожидаемое и фактическое время подачи |
| `molds` | code | Паспорт пресс-формы: изделие, число гнёзд по паспорту |
| `mold_setups` | id (уникально machine_id, shift_id, effective_at) | Подтверждённое число рабочих гнёзд с определённого момента смены |
| `mold_counts` | id → `mold_setups.id` | Независимый подсчёт: циклов, ожидалось и фактически изделий |
| `changeovers` | machine_id, shift_id, record_id | Переналадка: последняя годная до, первый цикл после, приёмка первой годной ОТК |
| `quality_observations` | id | Дефект: партия сырья, форма, гнездо, цикл, количество брака |

### Служебные

| Таблица | Ключ | Что хранит |
| --- | --- | --- |
| `audit_log` | id | Журнал действий: кто, когда, что изменил (до / после). Также хранит запросы сверки телеметрии, связи ремонтов и мероприятия по улучшению |
| `import_batches` | id | История загрузок: источник, режим, отчёт с показателями смен «до → после» |
| `accounts` | username | Учётные записи (рабочий режим): имя, роль, хеш пароля (scrypt) |
| `login_sessions` | token_hash | Сеансы входа: хеш токена cookie, срок, демо-роль |

## Где что считается

Итоговые метрики не хранятся в БД — всё считается из сырых таблиц при запросе, поэтому после переимпорта цифры всегда актуальны. Исключение — снимки показателей «до → после» в `import_batches`: это история версий отчёта, а не источник цифр на экранах.

| Метрика | Из каких таблиц | Где формула |
| --- | --- | --- |
| OEE, A / P / Q, водопад потерь | shifts, states, cycles, quality | `backend/app/domain/oee.py` |
| Минуты по причинам | stops + master_decisions + ai_analyses | `backend/app/services/review_service.py` |
| Прогноз выпуска | shifts, states, cycles, planned_breaks, mold_setups | `backend/app/domain/forecast.py` |
| Одновременные простои | states (STOP всех станков за день) | `backend/app/domain/concurrent_stops.py` |
| Повторяющиеся потери, ремонты | notes, messages, states + решения | `backend/app/analytics/`, `services/analytics_service.py` |
| Точность ИИ | ai_training_examples | `backend/app/ai/training.py` |
