"""What's new: the changelog of the releases, in the language of the person asking. The same files feed the GitHub release notes (`scripts/changelog.py`).

A release's entries are written once, in Dutch and English, by the pull requests that made them (`changelog.d/`); when the pipeline raises VERSION it
turns them into `changelog/<version>.json`, which the image carries (`/app/changelog`, the repository's `changelog/` in a checkout). This only reads.

`GET /api/whats-new` is for everybody who is signed in (nothing in it is about the installation):
  ?since=X.Y.Z   only the versions newer than X.Y.Z (what the pop-up shows after an update)
  ?limit=N       only the N newest (a person with no remembered version gets the latest one, not the whole history)
  neither        all of them (the screen under Settings -> About)
Versions newer than the one running are left out, so a development checkout never announces what it does not have. A file that cannot be read is
skipped with a warning in the log: the changelog is never a reason for the app not to start or a page not to load.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request

from .http import login_required
from .i18n import request_language

bp = Blueprint("whatsnew", __name__, url_prefix="/api/whats-new")
TYPES = ("new", "improved", "fix")
_VERSION = re.compile(r"\d+\.\d+\.\d+")


@bp.before_request
@login_required
def _guard():
    """Every route here needs a session."""


def _directory() -> Path:
    # /app/changelog in the container, the repository root in a checkout (the same places VERSION is looked for).
    for parent in Path(__file__).resolve().parents[1:3]:
        if (parent / "changelog").is_dir():
            return parent / "changelog"
    return Path(__file__).resolve().parents[1] / "changelog"


def _key(version: str) -> tuple:
    return tuple(int(part) for part in version.split("."))


@lru_cache(maxsize=4)
def _releases(directory: str) -> tuple:
    """((version, date, entries), ...) newest first, as written. Read once: the files are part of the image and do not change while it runs."""
    found = []
    for path in Path(directory).glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            entries = [e for e in data["entries"] if e["type"] in TYPES and isinstance(e.get("en"), str)]
            if _VERSION.fullmatch(path.stem) and data["version"] == path.stem and entries:
                found.append((path.stem, str(data["date"]), tuple(entries)))
        except (OSError, ValueError, KeyError, TypeError):
            current_app.logger.warning("Changelog file %s cannot be read; it is left out.", path.name)
    return tuple(sorted(found, key=lambda item: _key(item[0]), reverse=True))


def releases(lang: str, since: str = "", limit: int | None = None, current: str = "") -> list:
    """[{version, date, entries: [{type, text}]}] newest first, the text in `lang` (English where a language is missing)."""
    out = []
    for version, day, entries in _releases(str(_directory())):
        if current and _VERSION.fullmatch(current) and _key(version) > _key(current):
            continue
        if since and _key(version) <= _key(since):
            continue
        out.append({"version": version, "date": day,
                    "entries": [{"type": e["type"], "text": e.get(lang) or e["en"]} for e in entries]})
    return out[:limit] if limit else out


@bp.get("")
def get_whats_new():
    since = request.args.get("since", "").strip()
    if since and not _VERSION.fullmatch(since):
        since = ""                                           # something remembered in a browser that is not a version: treat it as "never seen one"
    try:
        limit = max(int(request.args.get("limit", "0")), 0) or None
    except ValueError:
        limit = None
    from . import VERSION                                    # imported here: this module is imported by the package
    return jsonify({"current": VERSION, "versions": releases(request_language(), since, limit, VERSION)})
