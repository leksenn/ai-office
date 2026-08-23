"""Архитектурные тесты: зафиксированные решения проекта как исполняемые проверки.

Каждый тест охраняет решение из документов проекта. Ломается тест — значит,
кто-то нарушил зафиксированный принцип, и это надо обсуждать, а не чинить тест.
"""

from __future__ import annotations

import ast
from pathlib import Path

import sqlalchemy as sa

from aioffice.models import Base

SRC = Path(__file__).resolve().parent.parent / "src" / "aioffice"
TESTS = Path(__file__).resolve().parent
REPO_ROOT = Path(__file__).resolve().parent.parent


# ---------- FR-9: business_id в каждой таблице (мультитенантность) ----------

#: Таблицы-исключения: сам бизнес — корень тенанта.
TENANCY_EXEMPT = {"business"}


def test_every_table_has_business_id():
    missing = [
        t.name
        for t in Base.metadata.tables.values()
        if t.name not in TENANCY_EXEMPT and "business_id" not in t.columns
    ]
    assert missing == [], f"Таблицы без business_id: {missing} — данные клиентов смешаются"


# ---------- FR-3: деньги — только целые минорные единицы ----------

MONEY_MARKERS = ("price", "amount", "cost", "margin", "total")


def test_money_columns_are_integers():
    bad = [
        f"{t.name}.{c.name}: {c.type}"
        for t in Base.metadata.tables.values()
        for c in t.columns
        if any(m in c.name for m in MONEY_MARKERS) and not isinstance(c.type, sa.Integer)
    ]
    assert bad == [], f"Денежные колонки обязаны быть Integer (минорные единицы): {bad}"


def test_no_float_or_numeric_columns_in_core():
    bad = [
        f"{t.name}.{c.name}"
        for t in Base.metadata.tables.values()
        for c in t.columns
        if isinstance(c.type, sa.Numeric)  # Float наследует Numeric — ловится тоже
    ]
    assert bad == [], f"Float/Numeric в ядре запрещены (0.1 + 0.2 != 0.3): {bad}"


# ---------- Импорты: роли не зовут друг друга; LLM SDK — только через адаптер ----------

ROLE_NAMES = {"logist", "purchaser", "consulting", "scout", "secretary", "analyst"}
LLM_SDKS = {"anthropic", "openai", "litellm", "google.genai", "mistralai"}


def _imports_of(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_roles_do_not_import_each_other():
    """«Роль не командует ролью» (core-roles, раздел 1).

    Учётные сервисы (services/*) — общее ядро, их зовут все. Запрет — на связь
    модулей ролей между собой. Каталог roles/ появится с итерации 3 — контракт уже ждёт.
    """
    roles_dir = SRC / "roles"
    if not roles_dir.exists():
        return
    violations = []
    for f in roles_dir.glob("*.py"):
        others = ROLE_NAMES - {f.stem}
        for imp in _imports_of(f):
            if any(imp.endswith(f"roles.{other}") for other in others):
                violations.append(f"{f.stem} -> {imp}")
    assert violations == [], f"Роль импортирует роль: {violations}"


def test_core_does_not_import_roles():
    """Направление зависимостей: роли → ядро, и никогда обратно (core-roles §1).

    Учётное ядро (services/, models.py) о ролях не знает: уведомляет их только
    фактами-сигналами через шину. Импорт роли из ядра — то самое «роль командует
    ролью», которое проявится позже, когда логист переедет в roles/. Слой входа
    (api.py) под запрет не подпадает: он и есть точка сборки.
    """
    core = list((SRC / "services").glob("*.py")) + [SRC / "models.py"]
    violations = [
        f"{f.relative_to(SRC)} -> {imp}"
        for f in core
        if f.exists()
        for imp in _imports_of(f)
        if imp == "aioffice.roles" or imp.startswith("aioffice.roles.")
    ]
    assert violations == [], f"Ядро импортирует роль: {violations}"


def test_llm_sdk_only_via_adapter():
    """Слой-адаптер LLM (dev-kickoff, раздел 2): SDK не разбредаются по коду."""
    violations = []
    for f in SRC.rglob("*.py"):
        if "llm" in f.parts:
            continue  # адаптеру можно
        bad = [
            imp
            for imp in _imports_of(f)
            if any(imp == sdk or imp.startswith(sdk + ".") for sdk in LLM_SDKS)
        ]
        if bad:
            violations.append(f"{f.relative_to(SRC)}: {bad}")
    assert violations == [], f"Прямой вызов LLM SDK мимо адаптера: {violations}"


# ---------- Секреты: дешёвый локальный заслон (полноценный — gitleaks в CI) ----------

SECRET_MARKERS = ("sk-ant-", "sk-proj-", "AKIA", "ghp_", "xoxb-", "BEGIN RSA PRIVATE")


def test_no_obvious_secrets_in_sources():
    violations = []
    for f in list(SRC.rglob("*.py")) + list(TESTS.rglob("*.py")):
        text = f.read_text(encoding="utf-8")
        for marker in SECRET_MARKERS:
            if marker in text and f.name != "test_architecture.py":
                violations.append(f"{f.name}: {marker}")
    assert violations == [], f"Похоже на ключ в коде: {violations}"


# ---------- vNext canon: Markdown is the source, YAML is its guarded projection ----------

SECTION_31_HEADING = "# 31. Machine-readable invariant index"
PROJECTION_BEGIN = "# BEGIN SECTION 31 PROJECTION"
PROJECTION_END = "# END SECTION 31 PROJECTION"


def _section_31_projection() -> str:
    architecture = (REPO_ROOT / "docs" / "architecture-vnext.md").read_text(encoding="utf-8")
    section = architecture.split(SECTION_31_HEADING, maxsplit=1)[1]
    return section.split("```yaml", maxsplit=1)[1].split("```", maxsplit=1)[0].strip()


def _standalone_projection() -> str:
    index = (REPO_ROOT / "docs" / "aioffice-canon-index.yaml").read_text(encoding="utf-8")
    return index.split(PROJECTION_BEGIN, maxsplit=1)[1].split(PROJECTION_END, maxsplit=1)[0].strip()


def test_vnext_canon_yaml_projection_matches_markdown_section_31():
    """The standalone YAML is an exact projection, never a second source of truth."""
    assert _standalone_projection() == _section_31_projection(), (
        "docs/aioffice-canon-index.yaml drifted from docs/architecture-vnext.md section 31"
    )
