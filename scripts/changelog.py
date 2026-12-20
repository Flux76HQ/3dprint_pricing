#!/usr/bin/env python3
"""The changelog: what is new in a release, written once, per pull request, in both languages of the app.

One source feeds three places, so they cannot disagree: the *What's new* pop-up and screen in the app, the GitHub release notes, and the history in the repository.

  changelog.d/<name>.json        written by a pull request: {"entries": [{"type": "new|improved|fix", "nl": "...", "en": "..."}]}
  changelog/<X.Y.Z>.json         made by the pipeline when it raises VERSION (`bump_version.py` calls `collect`): the entries of the pull
                                 requests that earned that number, with its date. Shipped in the image; the server reads these.

  python scripts/changelog.py check [--base-ref origin/beta --labels a,b]   a pull request: fragments valid, and one added when code changed
  python scripts/changelog.py validate                                      every fragment and every versioned file is valid (a promotion)
  python scripts/changelog.py notes --repo OWNER/REPO [--previous X.Y.Z]    the GitHub release notes for what is newer than --previous, in Markdown
  python scripts/changelog.py release-notes --tag vX.Y.Z[-beta.N] ...       what the release workflows publish: the `## <tag>` section of CHANGELOG.md when
                                                                            someone wrote one (it wins), otherwise `notes`; exit 1 when there is neither

The pull request does not know its version number (the pipeline gives it one after the merge), which is why it writes a fragment and not a
versioned file, and why two pull requests never touch the same file. A pull request that has nothing worth telling (a refactor, a test) carries
the label `no-changelog` instead of a fragment.
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

TYPES = ("new", "improved", "fix")                      # the order they are shown in
LANGUAGES = ("nl", "en")                                # every entry says it in each of them
MAX_TEXT = 300                                          # one line a person reads in a pop-up, not a paragraph
FRAGMENTS = Path("changelog.d")
RELEASES = Path("changelog")
SKIP_LABEL = "no-changelog"
HEADINGS = {                                            # the GitHub notes carry both languages, English first
    "en": ("What's new", {"new": "New", "improved": "Improved", "fix": "Fixed"}, "Full changelog"),
    "nl": ("Wat is er nieuw", {"new": "Nieuw", "improved": "Verbeterd", "fix": "Opgelost"}, "Volledige wijzigingenlijst"),
}
NOTES_ORDER = ("en", "nl")                              # the notes on GitHub: English first
VERSION = re.compile(r"\d+\.\d+\.\d+")


def version_key(value: str) -> tuple:
    return tuple(int(part) for part in value.split("."))


def validate_entries(data, where: str) -> list:
    """The entries of a fragment or a versioned file, or ValueError saying which one is wrong and why."""
    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries:
        raise ValueError(f'{where}: needs {{"entries": [...]}} with at least one entry.')
    for number, entry in enumerate(entries, 1):
        label = f"{where}, entry {number}"
        if not isinstance(entry, dict) or set(entry) != {"type", *LANGUAGES}:
            raise ValueError(f'{label}: needs exactly "type" and one text per language ({", ".join(LANGUAGES)}).')
        if entry["type"] not in TYPES:
            raise ValueError(f'{label}: type "{entry["type"]}" is not one of {", ".join(TYPES)}.')
        for language in LANGUAGES:
            text = entry[language]
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"{label}: the {language} text is empty.")
            if len(text) > MAX_TEXT or "\n" in text or "<" in text or ">" in text:
                raise ValueError(f"{label}: the {language} text is one plain line of at most {MAX_TEXT} characters (no line break, no HTML).")
    return entries


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{path}: not readable JSON ({exc}).") from None


def fragment_files(root: Path = Path(".")) -> list:
    return sorted((root / FRAGMENTS).glob("*.json"))


def release_files(root: Path = Path(".")) -> list:
    return sorted((root / RELEASES).glob("*.json"), key=lambda p: version_key(p.stem) if VERSION.fullmatch(p.stem) else (0,))


def validate_all(root: Path = Path(".")) -> int:
    """Every fragment and every versioned file in the tree. Returns how many files were read."""
    files = fragment_files(root)
    for path in files:
        validate_entries(read_json(path), str(path))
    releases = release_files(root)
    for path in releases:
        if not VERSION.fullmatch(path.stem):
            raise ValueError(f"{path}: a versioned file is named X.Y.Z.json.")
        data = read_json(path)
        validate_entries(data, str(path))
        if data.get("version") != path.stem or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(data.get("date", ""))):
            raise ValueError(f'{path}: "version" must be {path.stem} and "date" a day (YYYY-MM-DD).')
    return len(files) + len(releases)


def write_release(version: str, day: str, entries: list, root: Path = Path(".")) -> Path:
    """`changelog/<version>.json`. A file that is already there is not overwritten: a number is given out once."""
    path = root / RELEASES / f"{version}.json"
    if path.exists():
        raise ValueError(f"{path} already exists; a version is written once.")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": version, "date": day, "entries": entries}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def releases_after(previous: str, root: Path = Path(".")) -> list:
    """[(version, date, entries)] of every versioned file newer than `previous` ("" for all), newest first."""
    found = []
    for path in release_files(root):
        data = read_json(path)
        if VERSION.fullmatch(path.stem) and (not previous or version_key(path.stem) > version_key(previous)):
            found.append((path.stem, data["date"], validate_entries(data, str(path))))
    return sorted(found, key=lambda item: version_key(item[0]), reverse=True)


def notes(previous: str, repo: str, current: str, root: Path = Path(".")) -> str:
    """The GitHub release notes: English, then Dutch, a heading per version, the entries grouped by type. Empty when nothing is written for
    what is newer than `previous`; the workflow then lets GitHub generate the notes as before."""
    found = releases_after(previous, root)
    if not found:
        return ""
    parts = []
    for language in NOTES_ORDER:
        title, names, _ = HEADINGS[language]
        parts.append(f"## {title}\n")
        for version, day, entries in found:
            parts.append(f"### {version} ({day})\n")
            for kind in TYPES:
                lines = [f"- {entry[language]}" for entry in entries if entry["type"] == kind]
                if lines:
                    parts.append(f"**{names[kind]}**\n\n" + "\n".join(lines) + "\n")
    if previous and repo:
        parts.append(f"**{HEADINGS['en'][2]}**: https://github.com/{repo}/compare/v{previous}...v{current}\n")
    return "\n".join(parts)


def release_notes(tag: str, previous: str, repo: str, written_file: Path = Path("CHANGELOG.md"), root: Path = Path(".")) -> str:
    """The body of the GitHub Release for `tag`: the section of CHANGELOG.md that somebody wrote for it (the owner wording a release himself), else the text the
    pull requests wrote since the previous stable release. "" when there is neither; the workflow then stops before anything is tagged."""
    from release_notes import section                                                       # the one reader of CHANGELOG.md (a copy of App-Guidance's template)

    if written_file.exists():
        text = section(written_file.read_text(encoding="utf-8"), tag)
        if text:
            return text + "\n"
    return notes(previous, repo, tag.removeprefix("v"), root)


def git(*args: str) -> str:
    return subprocess.run(["git", "--no-pager", *args], capture_output=True, text=True, check=True).stdout


def check_pull_request(base_ref: str, labels) -> str:
    """A pull request into beta: the fragments it carries are valid, and when it changes code or build files it adds one (or says why not)."""
    from check_version_bump import changed_files, is_doc_only, is_protected               # the one list of what counts as code

    changed = changed_files(base_ref)
    added = [p for p in git("diff", "--name-only", "--diff-filter=AM", f"{base_ref}...HEAD", "--", str(FRAGMENTS)).splitlines() if p.endswith(".json")]
    for path in added:
        if Path(path).exists():
            validate_entries(read_json(Path(path)), path)
    if added:
        return f"{len(added)} changelog fragment(s) valid."
    if SKIP_LABEL in labels:
        return f"No changelog fragment, and the label `{SKIP_LABEL}` says that is right."
    if any(is_protected(p) and not is_doc_only(p) for p in changed):
        raise ValueError(
            "This pull request changes code or build files but adds no changelog fragment.\n"
            f"Fix: add `{FRAGMENTS}/<name>.json` with what changed for a user, in Dutch and English, for example\n"
            '  {"entries": [{"type": "fix", "nl": "…", "en": "…"}]}   (type: new, improved or fix)\n'
            f"or, for work nobody using the app would notice (a refactor, a test), put the label `{SKIP_LABEL}` on the pull request.")
    return "Only documentation changed: no changelog fragment needed."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check")
    check.add_argument("--base-ref", default="origin/beta")
    check.add_argument("--labels", default="", help="comma separated labels of the pull request")
    sub.add_parser("validate")
    release = sub.add_parser("release-notes")
    release.add_argument("--tag", required=True)
    release.add_argument("--repo", default="")
    release.add_argument("--previous", default="", help="the last stable release: only what is newer is generated")
    release.add_argument("--file", default="CHANGELOG.md")
    note = sub.add_parser("notes")
    note.add_argument("--repo", default="")
    note.add_argument("--previous", default="", help="the version of the previous release: only what is newer is in the notes")
    note.add_argument("--version-file", default="VERSION")
    args = parser.parse_args()

    if args.command == "check":
        validate_all()
        print(check_pull_request(args.base_ref, [x.strip() for x in args.labels.split(",") if x.strip()]))
    elif args.command == "validate":
        print(f"{validate_all()} changelog file(s) valid.")
    elif args.command == "release-notes":
        text = release_notes(args.tag, args.previous, args.repo, Path(args.file))
        if not text.strip():
            raise ValueError(f"No release notes for {args.tag}: there is no `## {args.tag}` section in {args.file} and nothing in {RELEASES}/ is newer than "
                             f"{args.previous or 'the beginning'}. Write the section (English first, Dutch second) or add changelog fragments on beta, then run it again.")
        sys.stdout.write(text)
    else:
        sys.stdout.write(notes(args.previous, args.repo, Path(args.version_file).read_text(encoding="utf-8").strip()))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
