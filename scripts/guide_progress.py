"""Keep the translation progress table in guide/README.md up to date.

The table sits between two HTML comment markers and is built from the files in guide/<folder>/.
CI fails when it is out of date; fix it with:

    python3 scripts/guide_progress.py --write
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from task_autopilot import LANGUAGES, ROOT, chapters

START = "<!-- translation-progress:start -->"
END = "<!-- translation-progress:end -->"

# Name shown in the table: the language's own name, then English. Falls back to the English name.
NATIVE = {
    "ar": "العربية (Arabic)",
    "bn": "বাংলা (Bengali)",
    "de": "Deutsch (German)",
    "es": "Español (Spanish)",
    "fr": "Français (French)",
    "he": "עברית (Hebrew)",
    "hi": "हिंदी (Hindi)",
    "id": "Bahasa Indonesia (Indonesian)",
    "it": "Italiano (Italian)",
    "ja": "日本語 (Japanese)",
    "ko": "한국어 (Korean)",
    "pl": "Polski (Polish)",
    "pt-BR": "Português (Portuguese)",
    "sr": "Srpski (Serbian)",
    "th": "ไทย (Thai)",
    "tr": "Türkçe (Turkish)",
    "uk": "Українська (Ukrainian)",
    "vi": "Tiếng Việt (Vietnamese)",
    "zh": "中文 (Chinese)",
}


def _label(page: str) -> str:
    if page == "glossary.md":
        return "glossary"
    if page == "faq.md":
        return "FAQ"
    return str(int(page.split("-", 1)[0]))


def progress(root: Path = ROOT) -> list[tuple[str, int, int, list[str]]]:
    """(folder, translated, total, missing labels) per guide language, most complete first."""
    pages = chapters(root)
    rows = []
    for folder in LANGUAGES:
        if not (root / "guide" / folder).is_dir():
            continue
        missing = [_label(p) for p in pages if not (root / "guide" / folder / p).exists()]
        rows.append((folder, len(pages) - len(missing), len(pages), missing))
    return sorted(rows, key=lambda row: (-row[1], row[0]))


def render_table(root: Path = ROOT) -> str:
    lines = [
        "| Language | Translated | Still in English |",
        "| --- | --- | --- |",
    ]
    for folder, done, total, missing in progress(root):
        name = NATIVE.get(folder, LANGUAGES[folder])
        percent = round(100 * done / total)
        still = ", ".join(missing) or "nothing"
        lines.append(f"| [{name}]({folder}/README.md) | {done} of {total} pages ({percent}%) | {still} |")
    return "\n".join(lines)


def updated_readme(text: str, root: Path = ROOT) -> str:
    before, start, rest = text.partition(START)
    _, end, after = rest.partition(END)
    if not start or not end:
        raise ValueError(f"guide/README.md needs the {START} and {END} markers")
    return f"{before}{START}\n{render_table(root)}\n{END}{after}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="rewrite guide/README.md in place")
    args = parser.parse_args(argv)
    path = ROOT / "guide" / "README.md"
    text = path.read_text(encoding="utf-8")
    new = updated_readme(text)
    if args.write:
        path.write_text(new, encoding="utf-8")
    elif new != text:
        print("guide/README.md translation table is out of date: run python3 scripts/guide_progress.py --write")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
