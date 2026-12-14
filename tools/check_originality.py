"""Find our lines that are too close to the games' own.

Compares every string in the integration with private reference copies of the
games' dialogue (plain text in reference/, which git ignores: the dialogue is
Valve's and never goes into this repository). Prints runs of words they share.

    .venv/bin/python tools/check_originality.py [--words 5]
"""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
import re

ROOT = Path(__file__).parents[1]


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--words", type=int, default=5, help="shared words in a row that count")
    size = parser.parse_args().words
    original: set[tuple[str, ...]] = set()
    for path in (ROOT / "reference").glob("*.txt"):
        for line in path.read_text().splitlines():
            w = words(line)
            original |= {tuple(w[i:i + size]) for i in range(len(w) - size + 1)}
    if not original:
        raise SystemExit("No reference text in reference/: nothing to compare with.")
    for path in sorted((ROOT / "custom_components").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                w = words(node.value)
                for i in range(len(w) - size + 1):
                    if tuple(w[i:i + size]) in original:
                        print(f"{path.relative_to(ROOT)}:{node.lineno}: {' '.join(w[i:i + size])}")


if __name__ == "__main__":
    main()
