"""`scope_manifest` в SPEC — исполняемая граница объёма, а не проза.

Два дефекта итерации 3.2 нашлись глазами и оба машинно проверяемы:

- `src/aioffice/roles/purchaser.py` стоял одновременно в списке затрагиваемых файлов
  (перевод `_is_double_restock` на общий помощник) и в списке запрещённых
  (инвариант 9, критерий закрытия 6);
- SPEC ссылался на `purchaser._emit_stockout`, которого в коде нет — денежный факт
  кладёт `purchaser.on_stock_depleted`.

Проверки детерминированные. Эвристики по backticks, Markdown-ссылкам, номерам строк
и любой другой прозе тут нет намеренно: разбирается только явная разметка
`scope_manifest` во front matter, и только она. Обобщённого фреймворка для SPEC этот
модуль не строит — он охраняет доказанные failure mode, ничего сверх.

Охрана самой охраны (Gate 3.2-C, дефекты первой редакции сторожа):

- отсутствие поля манифеста было равно пустому списку, то есть удаление
  `forbidden_files` давало зелёный прогон вместо красного. Теперь все четыре поля
  обязательны, и отсутствующее поле — явный FAIL, а не пустой список;
- неоднозначный module/path match трактовался как «символ не найден», то есть B2
  проходил по неразрешимой ссылке. Теперь неоднозначность — явная ошибка guard,
  fail-closed;
- `forbidden_files` не проверялся на существование, и опечатка в запрещённом пути
  молча снимала запрет. Теперь каждая запись обязана указывать на реальный путь;
- пустой список проходил зелёным: обязательность поля закрывала удаление блока, но не
  изъятие из него единственной строки, и проверки по этому полю снова начинали
  проходить при нуле проверенных случаев. Теперь пустой список — FAIL для
  `forbidden_files` (иначе граница объёма ничего не ограничивает) и для
  `existing_symbols` (иначе B1, поймавшая `purchaser._emit_stockout`, не проверяет
  ни одного символа).

Непустота требуется не от всех полей, а от перечисленных в `NON_EMPTY_FIELDS`. На
`new_symbols` она намеренно не распространяется: по жизненному циклу ниже к закрытию
итерации 3.2 этот список обязан стать пустым, и требование непустоты запретило бы
закрыть итерацию. `touched_files` не включён по той же причине, по которой к нему не
применяется проверка существования, — состав будущей работы задаёт SPEC, а не сторож.

Требование существования относится только к `forbidden_files`: одобренный SPEC
заранее перечисляет ещё не созданные файлы в `touched_files` (`services/integrity.py`,
миграция 0005), и требовать их существования значило бы запретить планирование.

Жизненный цикл `new_symbols` (записан в самом SPEC): символ переезжает в
`existing_symbols` тем же коммитом, который его создаёт, и к закрытию итерации
`new_symbols` пуст. Проверка B2 поэтому не ослабляется после появления символа —
она краснеет и требует обновить manifest вместе с реализацией.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"
PACKAGE = "aioffice"
PACKAGE_ROOT = SRC / PACKAGE

#: SPEC, у которых есть `scope_manifest`. Список явный: молчаливое расширение на все
#: SPEC превратило бы охрану доказанного дефекта в обобщённый фреймворк.
SPECS_WITH_MANIFEST = ("SPEC-iter3.2.md",)


#: Поля манифеста. Список закрыт и обязателен целиком: неизвестное поле — дрейф
#: разметки, отсутствующее — дыра в границе объёма. Ни то, ни другое не пустой список.
MANIFEST_FIELDS = ("touched_files", "forbidden_files", "existing_symbols", "new_symbols")

#: Поля, которым пустой список запрещён. Пустота здесь — не заявление «здесь пусто», а
#: ноль проверенных случаев: граница объёма без единого запрета и B1 без единого символа.
#: `new_symbols` сюда не входит намеренно — пустота там валидное состояние жизненного
#: цикла (закрытие итерации), а не дыра.
NON_EMPTY_FIELDS = ("forbidden_files", "existing_symbols")

_FIELD_RE = re.compile(r"^  ([a-z_]+):[ \t]*$")
_ITEM_RE = re.compile(r"^    - (\S.*?)[ \t]*$")


class AmbiguousSymbolPath(AssertionError):
    """Точечный путь манифеста совпал с несколькими файлами пакета.

    Отдельный тип, потому что это не «символа нет»: неразрешимую ссылку нельзя
    засчитать ни в пользу B1, ни в пользу B2. Guard обязан покраснеть и потребовать
    однозначный путь в SPEC.
    """


def _manifest(path: Path) -> dict[str, list[str]]:
    """`scope_manifest` из front matter документа.

    Читается строго по форме: блок `scope_manifest:` во front matter, внутри — только
    известные поля и списки строк. Всё, что в эту форму не укладывается, — ошибка теста,
    а не повод угадывать. Свой разбор вместо YAML-парсера здесь потому, что форма
    фиксирована и закрыта, а новая зависимость ради четырёх списков строк не окупается.

    Присутствие всех четырёх полей обязательно: отсутствие поля — не пустой список, а
    отсутствие заявления, и уравнивать их значит выдавать за проверку непроверенное.
    Для полей из `NON_EMPTY_FIELDS` пустой список тоже отвергается — он оставляет
    проверку без единого проверенного случая. Для остальных полей пустой список
    законен и означает ровно «здесь пусто».
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines and lines[0] == "---", f"{path.name}: front matter отсутствует"
    try:
        closing = lines.index("---", 1)
    except ValueError:  # pragma: no cover - защита от незакрытого front matter
        raise AssertionError(f"{path.name}: front matter не закрыт") from None
    front_matter = lines[1:closing]

    assert "scope_manifest:" in front_matter, f"{path.name}: scope_manifest отсутствует"
    body = front_matter[front_matter.index("scope_manifest:") + 1 :]

    result: dict[str, list[str]] = {}
    field: str | None = None
    for line in body:
        if not line.strip():
            continue
        if not line.startswith("  "):  # блок кончился — дальше другое поле front matter
            break
        if match := _FIELD_RE.match(line):
            field = match.group(1)
            assert field in MANIFEST_FIELDS, (
                f"{path.name}: неизвестное поле scope_manifest.{field}; "
                f"известные: {list(MANIFEST_FIELDS)}"
            )
            assert field not in result, f"{path.name}: поле scope_manifest.{field} объявлено дважды"
            result[field] = []
            continue
        if match := _ITEM_RE.match(line):
            assert field is not None, f"{path.name}: элемент списка вне поля: {line!r}"
            result[field].append(match.group(1))
            continue
        raise AssertionError(f"{path.name}: строка scope_manifest вне формы: {line!r}")

    absent = [f for f in MANIFEST_FIELDS if f not in result]
    assert absent == [], (
        f"{path.name}: в scope_manifest нет обязательных полей: {absent}. "
        "Отсутствующее поле — не пустой список, а непроверенная граница объёма."
    )

    empty = [f for f in NON_EMPTY_FIELDS if result[f] == []]
    assert empty == [], (
        f"{path.name}: поля scope_manifest пусты: {empty}. Пустой список здесь — не "
        "заявление «здесь пусто», а ноль проверенных случаев: проверки по такому полю "
        f"проходят, ничего не проверив. Итерация 3.2 обязана назвать хотя бы по одной "
        "записи в каждом из них."
    )

    return result


def _module_file(module_path: str, package_root: Path = PACKAGE_ROOT) -> Path | None:
    """Файл модуля по хвосту точечного пути внутри пакета.

    `deals` → `src/aioffice/services/deals.py`, `services.integrity` →
    `src/aioffice/services/integrity.py`. Совпадение по хвосту, а не по подстроке.

    Ровно один файл — путь; ни одного — `None` (символа нет); несколько —
    `AmbiguousSymbolPath`. Молчаливый выбор первого совпадения и молчаливый `None`
    на неоднозначности одинаково превращают guard в vacuous PASS.
    """
    parts = tuple(module_path.split("."))
    matches = [
        p
        for p in sorted(package_root.rglob("*.py"))
        if p.relative_to(package_root).with_suffix("").parts[-len(parts) :] == parts
    ]
    if len(matches) > 1:
        shown = sorted(str(p.relative_to(package_root)) for p in matches)
        raise AmbiguousSymbolPath(
            f"путь {module_path!r} совпал с несколькими модулями: {shown}. "
            "Неоднозначность не значит «символа нет» — уточни путь в SPEC."
        )
    return matches[0] if matches else None


def _module_level_names(tree: ast.Module) -> set[str]:
    """Имена, определённые на верхнем уровне модуля: функции, классы, присваивания."""
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def _resolves(symbol: str, package_root: Path = PACKAGE_ROOT) -> bool:
    """Резолвится ли `module[.sub].name` в модульный символ. Разбор — Python AST.

    Неоднозначный module/path match наружу уходит `AmbiguousSymbolPath`, а не `False`.
    """
    module_path, _, name = symbol.rpartition(".")
    assert module_path, f"символ без модуля: {symbol!r}"
    file = _module_file(module_path, package_root)
    if file is None:
        return False
    tree = ast.parse(file.read_text(encoding="utf-8"), filename=str(file))
    return name in _module_level_names(tree)


@pytest.mark.parametrize("spec_name", SPECS_WITH_MANIFEST)
def test_scope_manifest_touched_and_forbidden_do_not_intersect(spec_name: str) -> None:
    """A. Файл не может быть одновременно разрешён и запрещён к правке."""
    manifest = _manifest(REPO_ROOT / spec_name)
    both = sorted(set(manifest["touched_files"]) & set(manifest["forbidden_files"]))

    assert both == [], (
        f"{spec_name}: файлы стоят и в touched_files, и в forbidden_files: {both}. "
        "Граница объёма противоречит сама себе — правится SPEC, а не тест."
    )


def _check_forbidden_files_exist(spec_name: str, manifest: dict[str, list[str]]) -> None:
    """Тело проверки C. Отдельная функция, а не тело теста, ровно по одной причине:
    негативный тест обязан дёргать саму проверку, иначе он доказывает свою копию
    предиката, а не её. Удаление или инверсия этой функции краснит
    `test_manifest_rejects_nonexistent_forbidden_path`.
    """
    missing = [p for p in manifest["forbidden_files"] if not (REPO_ROOT / p).exists()]

    assert missing == [], (
        f"{spec_name}: forbidden_files указывают на несуществующие пути: {missing}. "
        "Запрет на несуществующий путь не запрещает ничего."
    )


@pytest.mark.parametrize("spec_name", SPECS_WITH_MANIFEST)
def test_scope_manifest_forbidden_files_exist(spec_name: str) -> None:
    """C. Запрещённый путь указывает на существующий файл репозитория.

    Только `forbidden_files`: опечатка в запрещённом пути молча снимает запрет, тогда
    как `touched_files` законно перечисляет ещё не созданные файлы одобренного SPEC.
    """
    _check_forbidden_files_exist(spec_name, _manifest(REPO_ROOT / spec_name))


@pytest.mark.parametrize("spec_name", SPECS_WITH_MANIFEST)
def test_scope_manifest_existing_symbols_resolve(spec_name: str) -> None:
    """B1. Каждый заявленный существующий символ есть в коде."""
    manifest = _manifest(REPO_ROOT / spec_name)
    missing = [s for s in manifest["existing_symbols"] if not _resolves(s)]

    assert missing == [], (
        f"{spec_name}: existing_symbols не резолвятся в код: {missing}. "
        "SPEC ссылается на символ, которого нет."
    )


@pytest.mark.parametrize("spec_name", SPECS_WITH_MANIFEST)
def test_scope_manifest_new_symbols_do_not_exist_yet(spec_name: str) -> None:
    """B2. Заявленный новый символ ещё не создан.

    Символ появился — manifest обновляется тем же коммитом: строка переезжает в
    `existing_symbols`. Ослаблять проверку нельзя, иначе `new_symbols` перестаёт
    отличать «ещё не сделано» от «сделано и забыто».
    """
    manifest = _manifest(REPO_ROOT / spec_name)
    already = [s for s in manifest["new_symbols"] if _resolves(s)]

    assert already == [], (
        f"{spec_name}: new_symbols уже существуют в коде: {already}. "
        "Перенеси их в existing_symbols тем же коммитом, который их создал."
    )


# --- Охрана самой охраны -------------------------------------------------------------
#
# Три теста ниже доказывают, что guard краснеет там, где первая редакция молчала.
# Без них исправление дефектов недоказуемо: зелёный прогон на здоровом дереве
# одинаково выглядит и при работающей проверке, и при отсутствующей.

#: Здоровый манифест-образец для негативных тестов. Пути и символы взяты реальные,
#: чтобы красным был ровно вносимый дефект, а не фон.
_SAMPLE_FIELDS: dict[str, list[str]] = {
    "touched_files": ["src/aioffice/services/deals.py"],
    "forbidden_files": ["src/aioffice/roles/purchaser.py"],
    "existing_symbols": ["deals._is_duplicate_product_name"],
    "new_symbols": ["services.integrity.violates"],
}


def _write_spec(tmp_path: Path, fields: dict[str, list[str]]) -> Path:
    """Файл SPEC с заданным `scope_manifest` во front matter."""
    lines = ["---", "scope_manifest:"]
    for field, items in fields.items():
        lines.append(f"  {field}:")
        lines.extend(f"    - {item}" for item in items)
    lines += ["---", "", "# Тестовый SPEC", ""]
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "SPEC-sample.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def test_manifest_rejects_missing_forbidden_files_field(tmp_path: Path) -> None:
    """Removal proof: удаление `forbidden_files` краснит guard, а не проходит молча.

    Это прямой контрпример к дефекту первой редакции, где отсутствующее поле
    предзаполнялось пустым списком и все проверки по нему становились vacuous PASS.
    """
    healthy = _write_spec(tmp_path / "ok", {**_SAMPLE_FIELDS})
    assert _manifest(healthy)["forbidden_files"] == _SAMPLE_FIELDS["forbidden_files"]

    without = {k: v for k, v in _SAMPLE_FIELDS.items() if k != "forbidden_files"}
    with pytest.raises(AssertionError, match="forbidden_files"):
        _manifest(_write_spec(tmp_path / "broken", without))


@pytest.mark.parametrize("field", NON_EMPTY_FIELDS)
def test_manifest_rejects_empty_non_empty_field(field: str, tmp_path: Path) -> None:
    """Пустой список в `forbidden_files` / `existing_symbols` краснит guard.

    Обход, который закрывает это правило: не удалять поле целиком (это уже ловится),
    а вынуть из него единственную строку. Внешне манифест остаётся полным, а проверки
    по этому полю начинают проходить при нуле проверенных случаев — A и C для
    `forbidden_files`, B1 для `existing_symbols`.
    """
    with pytest.raises(AssertionError, match=field):
        _manifest(_write_spec(tmp_path / "empty", {**_SAMPLE_FIELDS, field: []}))

    # Тот же манифест с одной строкой в этом поле разбирается штатно —
    # красное выше вызвано пустотой списка, а не поломкой образца.
    ok = _manifest(_write_spec(tmp_path / "ok", {**_SAMPLE_FIELDS}))
    assert ok[field] == _SAMPLE_FIELDS[field]


def test_manifest_allows_empty_new_symbols(tmp_path: Path) -> None:
    """Пустой `new_symbols` законен — это состояние закрытой итерации, а не дыра.

    Требование непустоты намеренно не распространено на это поле: по жизненному циклу
    выше к закрытию итерации 3.2 `new_symbols` обязан стать пустым, и непустота там
    означала бы запрет закрыть итерацию.
    """
    closed = _manifest(_write_spec(tmp_path, {**_SAMPLE_FIELDS, "new_symbols": []}))

    assert closed["new_symbols"] == []
    assert "new_symbols" not in NON_EMPTY_FIELDS


def test_manifest_rejects_nonexistent_forbidden_path(tmp_path: Path) -> None:
    """Опечатка в запрещённом пути краснит guard.

    `touched_files` тем же тестом остаётся свободен: несуществующий будущий файл там
    законен, и проверка C его не трогает.
    """
    # Здоровый манифест проверку C проходит — иначе красное ниже ничего не значило бы.
    healthy = _manifest(_write_spec(tmp_path / "ok", {**_SAMPLE_FIELDS}))
    _check_forbidden_files_exist("SPEC-sample.md", healthy)

    broken = _manifest(
        _write_spec(
            tmp_path / "broken",
            {
                **_SAMPLE_FIELDS,
                # ещё не созданный будущий файл SPEC — законен и проверку C не краснит
                "touched_files": ["src/aioffice/services/integrity.py"],
                "forbidden_files": ["src/aioffice/roles/purchacer.py"],  # опечатка
            },
        )
    )
    with pytest.raises(AssertionError, match="purchacer"):
        _check_forbidden_files_exist("SPEC-sample.md", broken)

    # Асимметрия предъявлена явно: несуществующий touched_files остаётся зелёным,
    # потому что проверка C определена только над forbidden_files.
    assert not (REPO_ROOT / broken["touched_files"][0]).exists()
    _check_forbidden_files_exist(
        "SPEC-sample.md", {**broken, "forbidden_files": _SAMPLE_FIELDS["forbidden_files"]}
    )


def test_ambiguous_module_path_fails_closed(tmp_path: Path) -> None:
    """Неоднозначный module/path match — ошибка guard, а не «символа ещё нет».

    Дефект первой редакции: `_module_file` возвращал `None` и на «не найдено», и на
    «найдено несколько», из-за чего B2 засчитывал неразрешимую ссылку как новый символ.
    """
    package_root = tmp_path / "pkg"
    for sub in ("alpha", "beta"):
        (package_root / sub).mkdir(parents=True)
        (package_root / sub / "shared.py").write_text("def violates(): ...\n")

    with pytest.raises(AmbiguousSymbolPath, match="shared"):
        _module_file("shared", package_root)

    with pytest.raises(AmbiguousSymbolPath, match="shared"):
        _resolves("shared.violates", package_root)

    # однозначные ветки продолжают отвечать по существу
    assert _resolves("alpha.shared.violates", package_root) is True
    assert _resolves("alpha.shared.missing", package_root) is False
    assert _resolves("gamma.absent", package_root) is False
