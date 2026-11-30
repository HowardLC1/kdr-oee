"""Role assignments are declared here. API endpoints depend on capabilities.

Для жюри: матрица прав восьми ролей. Права проверяет сервер на каждом запросе, а не интерфейс.
"""
from enum import StrEnum


class Permission(StrEnum):
    OVERVIEW = "overview"
    SHIFT_LIST = "shift:list"
    SHIFT = "shift:read"
    CYCLES = "cycles:read"
    REVIEW = "review:read"
    DECIDE = "review:write"
    LIVE = "live:control"
    MATERIALS = "materials:read"
    REQUEST_MATERIAL = "materials:create"
    DELIVER_MATERIAL = "materials:update"
    LOSSES = "losses:read"
    IMPROVEMENTS = "losses:improve"
    PLAN = "plan:read"
    REPAIRS = "repairs:read"
    LINK_REPAIRS = "repairs:write"
    COMPARE = "compare:read"
    IMPORT = "import"
    PILOT = "pilot"
    COVERAGE = "coverage:read"
    CHECK_COVERAGE = "coverage:write"
    COORDINATE = "dispatch:read"
    ASSIGN = "dispatch:assign"
    TASK_STATUS = "dispatch:update"
    TOOLING = "tooling:read"
    MOLD = "tooling:mold"
    CHANGEOVER = "tooling:changeover"
    QUALITY = "quality:write"
    AUDIT = "audit"


P = Permission
ROLE_LABELS = {
    "director": "Начальник производства",
    "master": "Мастер смены",
    "operator": "Оператор ТПА",
    "planner": "Плановик",
    "warehouse": "Кладовщик",
    "mechanic": "Механик",
    "technologist": "Технолог",
    "quality": "Специалист ОТК",
}
ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "director": frozenset(Permission),
    "master": frozenset({P.SHIFT_LIST, P.SHIFT, P.CYCLES, P.REVIEW, P.DECIDE, P.LIVE, P.MATERIALS,
                          P.REQUEST_MATERIAL, P.LOSSES, P.COMPARE, P.REPAIRS, P.COVERAGE,
                          P.CHECK_COVERAGE, P.COORDINATE, P.ASSIGN, P.TOOLING, P.MOLD, P.CHANGEOVER}),
    "operator": frozenset({P.SHIFT_LIST, P.SHIFT, P.CYCLES, P.LIVE, P.COORDINATE, P.TASK_STATUS,
                            P.MATERIALS, P.TOOLING}),
    "planner": frozenset({P.SHIFT_LIST, P.SHIFT, P.PLAN, P.COMPARE, P.COVERAGE, P.IMPORT}),
    "warehouse": frozenset({P.MATERIALS, P.DELIVER_MATERIAL}),
    "mechanic": frozenset({P.SHIFT_LIST, P.REPAIRS, P.LINK_REPAIRS, P.COORDINATE, P.TASK_STATUS}),
    "technologist": frozenset({P.SHIFT_LIST, P.SHIFT, P.CYCLES, P.COMPARE, P.TOOLING, P.MOLD,
                                P.CHANGEOVER, P.COORDINATE, P.TASK_STATUS}),
    "quality": frozenset({P.SHIFT_LIST, P.SHIFT, P.CYCLES, P.COVERAGE, P.TOOLING, P.QUALITY, P.COORDINATE,
                           P.TASK_STATUS}),
}
