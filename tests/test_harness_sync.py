"""Скиллы для Claude Code и для Codex обязаны совпадать по существу.

Скиллы живут в двух каталогах: `.claude/skills/` читает Claude Code, `.agents/skills/`
читает Codex. Копии расходятся молча — правку вносят в один каталог, второй остаётся со
старым текстом, и два харнесса начинают работать по разным правилам. Так уже случилось:
требование читать untracked-файлы и не считать пропущенные pg-тесты зелёными сначала
попало только в одну копию.

Различия между копиями допустимы ровно два, оба механические:

- синтаксис вызова скилла: `/preflight` в Claude Code, `$preflight` в Codex;
- имя файла с железными правилами: `CLAUDE.md` и `AGENTS.md`.

Тест приводит обе копии к общему виду по этим двум правилам и требует полного совпадения.
Любое другое расхождение — дрейф, и тест обязан на нём упасть.
"""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAUDE_SKILLS = REPO_ROOT / ".claude" / "skills"
CODEX_SKILLS = REPO_ROOT / ".agents" / "skills"

SKILL_NAMES = ("iteration", "preflight", "security-pass")


def _normalize(text: str) -> str:
    """Убирает различия, которые продиктованы харнессом, а не смыслом."""
    for skill in SKILL_NAMES:
        text = text.replace(f"${skill}", f"/{skill}")
    return text.replace("AGENTS.md", "CLAUDE.md")


def test_harness_both_skill_sets_have_the_same_skills() -> None:
    claude = {p.parent.name for p in CLAUDE_SKILLS.glob("*/SKILL.md")}
    codex = {p.parent.name for p in CODEX_SKILLS.glob("*/SKILL.md")}

    assert claude == set(SKILL_NAMES), (
        f".claude/skills: ожидались {SKILL_NAMES}, найдено {sorted(claude)}"
    )
    assert codex == set(SKILL_NAMES), (
        f".agents/skills: ожидались {SKILL_NAMES}, найдено {sorted(codex)}"
    )


@pytest.mark.parametrize("skill", SKILL_NAMES)
def test_harness_claude_and_codex_skill_texts_do_not_drift(skill: str) -> None:
    claude_file = CLAUDE_SKILLS / skill / "SKILL.md"
    codex_file = CODEX_SKILLS / skill / "SKILL.md"

    claude_lines = _normalize(claude_file.read_text(encoding="utf-8")).splitlines()
    codex_lines = _normalize(codex_file.read_text(encoding="utf-8")).splitlines()

    if claude_lines == codex_lines:
        return

    diverged = [
        f"  строка {i}:\n    .claude: {c!r}\n    .agents: {a!r}"
        for i, (c, a) in enumerate(zip(claude_lines, codex_lines), start=1)
        if c != a
    ]
    if len(claude_lines) != len(codex_lines):
        diverged.append(
            f"  разная длина: .claude {len(claude_lines)} строк, .agents {len(codex_lines)}"
        )

    pytest.fail(
        f"Копии скилла «{skill}» разошлись — правку внесли в один каталог, второй забыли.\n"
        + "\n".join(diverged)
    )


@pytest.mark.parametrize("skill", SKILL_NAMES)
def test_harness_codex_skills_are_explicit_invocation_only(skill: str) -> None:
    """`disable-model-invocation` во frontmatter — это Claude Code.

    Codex смотрит на `agents/openai.yaml`; без него скилл запускается неявно по
    совпадению формулировки, а все три скилла запускать должен владелец.
    """
    policy_file = CODEX_SKILLS / skill / "agents" / "openai.yaml"
    assert policy_file.exists(), f"нет {policy_file.relative_to(REPO_ROOT)}"

    text = policy_file.read_text(encoding="utf-8")
    assert "allow_implicit_invocation: false" in text, (
        f"{policy_file.relative_to(REPO_ROOT)}: неявный вызов не запрещён"
    )
