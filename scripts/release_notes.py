#!/usr/bin/env python3
"""Print the release notes of one version: the `## vX.Y.Z` section of CHANGELOG.md.

TEMPLATE (shared/templates/github/scripts). Copy to scripts/release_notes.py in the app repository.
The release workflow uses the output as the body of the GitHub Release, so what a reviewer reads
locally is what gets published (project-baseline.md section 5).

    python scripts/release_notes.py v2.24.0
    python scripts/release_notes.py v2.24.0-beta.1 --check

A version tag is `vX.Y.Z` or `vX.Y.Z-beta.N`. The section runs from its `## <tag>` heading to the
next `## ` heading. Exit code 1 when the section is missing or empty, and, with --check, when it
lacks an English block before a Dutch block (`# English`, then `# Nederlands`; the rule is
English first, Dutch second, both complete).
"""
import argparse
import re
import sys
from pathlib import Path

TAG = re.compile(r"^v\d+\.\d+\.\d+(-beta\.\d+)?$")


def section(text: str, tag: str) -> str:
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if re.match(rf"^##\s+{re.escape(tag)}(\s|$)", l)), None)
    if start is None:
        return ""
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^##\s+v\d", lines[i])), len(lines))
    return "\n".join(lines[start + 1:end]).strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("tag")
    ap.add_argument("--file", default="CHANGELOG.md")
    ap.add_argument("--check", action="store_true", help="also require English first, then Dutch")
    a = ap.parse_args()
    if not TAG.match(a.tag):
        print(f"::error::'{a.tag}' is not vX.Y.Z or vX.Y.Z-beta.N", file=sys.stderr)
        return 1
    body = section(Path(a.file).read_text(encoding="utf-8"), a.tag)
    if not body:
        print(f"::error file={a.file}::No '## {a.tag}' section (or it is empty) in {a.file}. "
              "Write the release notes, English first and Dutch second, before releasing.", file=sys.stderr)
        return 1
    if a.check:
        en, nl = body.find("English"), body.find("Nederlands")
        if en < 0 or nl < 0 or en > nl:
            print(f"::error file={a.file}::'{a.tag}' needs an English block first and a Dutch block second.",
                  file=sys.stderr)
            return 1
    print(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
