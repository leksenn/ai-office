#!/usr/bin/env python3
"""PostToolUse hook (matcher: Edit|Write) для AI Office.

Делает две вещи с ТОЛЬКО ЧТО изменённым .py-файлом:
  1. Гоняет ruff, если он установлен в проекте.
  2. Проверяет инварианты проекта, которые дорого нарушить и поздно заметить.

При нарушении возвращает {"decision": "block", "reason": ...} — Claude видит
список проблем и чинит сам. Во всех остальных случаях молча выходит с кодом 0.

Инварианты (ТЗ модуля 1 и dev-kickoff):
  FR-3  деньги — целые минорные единицы + валюта; float в деньгах запрещён
  FR-9  business_id в каждой модели (мультитенантность с первого дня)
  FR-7  сигнал не содержит вывода — выводы монополия консалтинга
  ---   роль не командует ролью: модуль роли не импортирует другую роль
  ---   ядро (services/, models.py) не импортирует роли: только шина сигналов
  ---   LLM только через слой-адаптер src/aioffice/llm/
  ---   секреты не в коде

Настройка — константы ниже.
"""

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

# --- настройка --------------------------------------------------------------
MODELS_DIR = "src/aioffice/models"  # где живут SQLAlchemy-модели
ROLES_DIR = "src/aioffice/roles"  # где живут роли ядра
# учётное ядро: зовут все, само о ролях не знает (api.py — точка сборки, ему можно)
CORE_PATHS = ("src/aioffice/services", "src/aioffice/models.py")
SOURCE_ROOT = "src/"  # каталог исходников: в путях он есть, в именах модулей — нет
LLM_ADAPTER_DIR = "src/aioffice/llm"  # единственное место, где можно звать LLM
BASE_CLASSES = {"Base", "DeclarativeBase"}  # базовый класс моделей
# модели, которым business_id не нужен по смыслу:
MODELS_WITHOUT_TENANT = {"Business"}
MONEY_WORDS = ("price", "amount", "cost", "sum", "total", "margin", "revenue")
CONCLUSION_KEYS = ("conclusion", "verdict", "recommendation", "advice")
SECRET_PATTERNS = (
    r"sk-ant-[A-Za-z0-9_-]{10,}",
    r"sk-[A-Za-z0-9]{20,}",
    r"ghp_[A-Za-z0-9]{20,}",
    r"AKIA[0-9A-Z]{16}",
)
MAX_OUTPUT = 4000
# ---------------------------------------------------------------------------


def read_input() -> dict:
    try:
        return json.loads(sys.stdin.read() or "{}")
    except (json.JSONDecodeError, ValueError):
        return {}


def block(reason: str) -> None:
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    sys.exit(0)


def module_prefix(directory: str) -> str:
    """`src/aioffice/roles` -> `aioffice.roles`: в импортах каталога исходников нет."""
    return directory.removeprefix(SOURCE_ROOT).replace("/", ".")


def rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def run_ruff(file: Path, root: Path) -> str | None:
    """Возвращает вывод ruff, если он нашёл проблемы. Нет ruff — None."""
    for candidate in (root / ".venv/bin/ruff", root / "venv/bin/ruff"):
        if candidate.exists():
            proc = subprocess.run(
                [str(candidate), "check", str(file)],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
            if proc.returncode != 0:
                out = (proc.stdout + proc.stderr).strip()
                return out[:MAX_OUTPUT] or None
            return None
    return None


def check_money(tree: ast.AST) -> list[str]:
    """FR-3: денежные поля не должны быть float."""
    problems = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.AnnAssign) or not isinstance(node.target, ast.Name):
            continue
        name = node.target.id.lower()
        if not any(w in name for w in MONEY_WORDS):
            continue
        annotation = ast.unparse(node.annotation)
        value = ast.unparse(node.value) if node.value else ""
        if "float" in annotation.lower() or "Float" in value or "Numeric" in value:
            problems.append(
                f"FR-3: поле `{node.target.id}` — денежное, но объявлено как "
                f"`{annotation}`. Деньги хранятся целыми минорными единицами "
                f"(int) плюс отдельное поле валюты. Float в деньгах запрещён."
            )
    return problems


def _declares_any(node: ast.ClassDef, names: set[str]) -> bool:
    """Объявлено ли в теле класса любое из имён — присваиванием или методом."""
    for stmt in node.body:
        if isinstance(stmt, ast.Assign):
            if any(t.id in names for t in stmt.targets if isinstance(t, ast.Name)):
                return True
        elif isinstance(stmt, ast.AnnAssign):
            if isinstance(stmt.target, ast.Name) and stmt.target.id in names:
                return True
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)) and stmt.name in names:
            return True  # declared_attr-метод
    return False


def check_tenant(tree: ast.AST, relpath: str) -> list[str]:
    """FR-9: у каждой модели есть business_id."""
    if not relpath.startswith(MODELS_DIR):
        return []
    problems = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        bases = {ast.unparse(b).split(".")[-1] for b in node.bases}
        if not bases & BASE_CLASSES:
            continue
        if node.name in MODELS_WITHOUT_TENANT:
            continue
        # Таблица — это класс с __tablename__ (или явным __table__). Сам декларативный
        # Base и миксины таблицами не являются, требовать с них business_id бессмысленно.
        # Форму объявления не угадываем: имя = ..., имя: тип = ..., declared_attr-метод —
        # иначе заслон обходится сменой синтаксиса, а не решением.
        if not _declares_any(node, {"__tablename__", "__table__"}):
            continue
        fields = {
            n.target.id
            for n in node.body
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name)
        }
        if "business_id" not in fields:
            problems.append(
                f"FR-9: модель `{node.name}` без поля `business_id`. "
                f"Мультитенантность — с первого дня; прикручивать её задним "
                f"числом дороже всего. Если модель намеренно общая для всех "
                f"бизнесов — добавь её в MODELS_WITHOUT_TENANT в этом хуке."
            )
    return problems


def check_signal_purity(source: str, relpath: str) -> list[str]:
    """FR-7: роль сообщает факт, не вывод."""
    if not relpath.startswith(ROLES_DIR):
        return []
    problems = []
    for key in CONCLUSION_KEYS:
        if re.search(rf"""["']{key}["']\s*:""", source):
            problems.append(
                f"FR-7: в файле роли встречается ключ `{key}`. Роль сообщает "
                f"только факт; вывод — монополия консалтинга. Перенеси это "
                f"в консалтинговый слой."
            )
    return problems


def check_role_isolation(tree: ast.AST, relpath: str) -> list[str]:
    """Роль не командует ролью: нет импортов из соседней роли."""
    parts = Path(relpath).parts
    roles_parts = Path(ROLES_DIR).parts
    if parts[: len(roles_parts)] != roles_parts or len(parts) <= len(roles_parts):
        return []
    own_role = parts[len(roles_parts)].removesuffix(".py")  # свой же подмодуль — не чужой
    prefix = module_prefix(ROLES_DIR)
    problems = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
        elif isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        for mod in names:
            if not mod.startswith(prefix + "."):
                continue
            other = mod[len(prefix) + 1 :].split(".")[0]
            if other and other != own_role:
                problems.append(
                    f"Роль не командует ролью: `{own_role}` импортирует "
                    f"`{mod}`. Данные читаются через общий слой данных, "
                    f"мнения передаются сигналами наверх, кросс-ролевая "
                    f"логика живёт только в консалтинге."
                )
    return problems


def check_core_independence(tree: ast.AST, relpath: str) -> list[str]:
    """Ядро (services/, models.py) о ролях не знает — только шина сигналов."""
    if not any(relpath.startswith(d) for d in CORE_PATHS):
        return []
    prefix = module_prefix(ROLES_DIR)
    problems = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
        elif isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        for mod in names:
            if mod == prefix or mod.startswith(prefix + "."):
                problems.append(
                    f"Ядро импортирует роль: `{relpath}` -> `{mod}`. Направление "
                    f"зависимостей одностороннее: роли зовут ядро, ядро о ролях не "
                    f"знает никогда. Уведомить роль можно только фактом-сигналом "
                    f"через шину (core-roles §1)."
                )
    return problems


def check_llm_adapter(tree: ast.AST, relpath: str) -> list[str]:
    """LLM вызывается только через слой-адаптер."""
    if relpath.startswith(LLM_ADAPTER_DIR):
        return []
    sdks = ("anthropic", "openai", "litellm", "google.genai", "google.generativeai")
    problems = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
        elif isinstance(node, ast.Import):
            names.extend(a.name for a in node.names)
        for mod in names:
            if any(mod == s or mod.startswith(s + ".") for s in sdks):
                problems.append(
                    f"Прямой импорт `{mod}` вне `{LLM_ADAPTER_DIR}/`. "
                    f"Модель задаётся конфигом, вызовы идут через адаптер — "
                    f"иначе смена модели превращается в правку по всему коду."
                )
    return problems


def check_secrets(source: str) -> list[str]:
    problems = []
    for pattern in SECRET_PATTERNS:
        if re.search(pattern, source):
            problems.append(
                "В файле похоже на захардкоженный ключ. Секреты не в коде "
                "и не в БД — только в секрет-хранилище."
            )
            break
    return problems


def main() -> None:
    data = read_input()
    file_path = (data.get("tool_input") or {}).get("file_path")
    if not file_path:
        sys.exit(0)

    file = Path(file_path)
    if file.suffix != ".py" or not file.exists():
        sys.exit(0)

    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", os.getcwd()))
    relpath = rel(file, root).replace(os.sep, "/")

    try:
        source = file.read_text(encoding="utf-8")
    except OSError:
        sys.exit(0)

    try:
        tree = ast.parse(source)
    except SyntaxError:
        sys.exit(0)  # файл в процессе правки — не мешаем

    problems: list[str] = []
    problems += check_money(tree)
    problems += check_tenant(tree, relpath)
    problems += check_signal_purity(source, relpath)
    problems += check_role_isolation(tree, relpath)
    problems += check_core_independence(tree, relpath)
    problems += check_llm_adapter(tree, relpath)
    problems += check_secrets(source)

    ruff_output = run_ruff(file, root)

    if not problems and not ruff_output:
        sys.exit(0)

    parts = [f"Проверка файла {relpath} не прошла."]
    if problems:
        parts.append("\nНарушены инварианты проекта:")
        parts += [f"  • {p}" for p in dict.fromkeys(problems)]
    if ruff_output:
        parts.append(f"\nruff:\n{ruff_output}")
    parts.append("\nИсправь причину. Не отключай проверку и не добавляй noqa.")
    block("\n".join(parts))


if __name__ == "__main__":
    main()
