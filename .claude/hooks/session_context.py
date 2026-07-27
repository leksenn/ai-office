#!/usr/bin/env python3
"""SessionStart hook для AI Office.

Кладёт в контекст сессии: ветку, незакоммиченные файлы, последние коммиты
и текущую итерацию плана разработки (если в корне лежит ITERATION).
Называет сессию по имени ветки.

Файл ITERATION — одна строка вида: 3 — закупщик, счёт
"""

import json
import subprocess
import sys
from pathlib import Path


def git(*args: str) -> str:
    try:
        return subprocess.run(
            ["git", *args], capture_output=True, text=True, timeout=5, check=False
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def main() -> None:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except (json.JSONDecodeError, ValueError):
        data = {}

    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if not branch:
        sys.exit(0)  # не git-репозиторий — молча выходим

    lines = [f"Текущая ветка: {branch}."]

    iteration_file = Path("ITERATION")
    if iteration_file.exists():
        text = iteration_file.read_text(encoding="utf-8").strip()
        if text:
            lines.append(f"Текущая итерация плана: {text}.")

    dirty = [ln.strip() for ln in git("status", "--porcelain").splitlines() if ln.strip()]
    if dirty:
        lines.append(f"Незакоммиченные изменения ({len(dirty)}):")
        lines += [f"  {d}" for d in dirty[:20]]
    else:
        lines.append("Рабочее дерево чистое.")

    commits = git("log", "--oneline", "-5")
    if commits:
        lines.append("Последние коммиты:")
        lines += [f"  {c}" for c in commits.splitlines()]

    out = {
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "\n".join(lines),
        }
    }
    if not data.get("session_title"):
        out["hookSpecificOutput"]["sessionTitle"] = branch

    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
