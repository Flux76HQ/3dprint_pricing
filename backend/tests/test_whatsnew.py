"""What's new: the changelog files of the image, read in the language of the person who asks, and never a reason for a page not to load."""
import json
from pathlib import Path

import pytest

from app import whatsnew
from tests.test_password import owner  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[2]


def release(folder: Path, version: str, *entries, day="2026-12-01", name=None):
    folder.mkdir(exist_ok=True)
    (folder / f"{name or version}.json").write_text(json.dumps({"version": version, "date": day, "entries": list(entries)}), encoding="utf-8")


def entry(kind="new", nl="Nieuw", en="New"):
    return {"type": kind, "nl": nl, "en": en}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A changelog folder of its own; the release that is running is 1.5.0."""
    path = tmp_path / "changelog"
    monkeypatch.setattr(whatsnew, "_directory", lambda: path)
    whatsnew._releases.cache_clear()
    monkeypatch.setattr("app.VERSION", "1.5.0")
    yield path
    whatsnew._releases.cache_clear()


def get(client, query="", headers=None):
    return client.get(f"/api/whats-new{query}", headers=headers or {})


def test_the_versions_come_newest_first_in_the_language_asked_for(owner, folder):
    release(folder, "1.3.0", entry("fix", "Opgelost", "Fixed"))
    release(folder, "1.10.0", entry("new", "Nieuw scherm", "A new screen"), entry("improved", "Sneller", "Faster"))
    release(folder, "1.4.0", entry())
    english = get(owner, headers={"X-Lang": "en"}).get_json()
    assert english["current"] == "1.5.0"
    assert [v["version"] for v in english["versions"]] == ["1.4.0", "1.3.0"]                  # 1.10.0 is newer than what runs: left out; 1.4.0 is after 1.3.0
    assert english["versions"][1]["entries"] == [{"type": "fix", "text": "Fixed"}]
    assert get(owner, headers={"X-Lang": "nl"}).get_json()["versions"][1]["entries"] == [{"type": "fix", "text": "Opgelost"}]


def test_a_version_that_is_not_newer_than_what_is_running_counts_numerically_not_as_text(owner, folder, monkeypatch):
    monkeypatch.setattr("app.VERSION", "1.10.0")
    release(folder, "1.9.0", entry())
    release(folder, "1.10.0", entry())
    assert [v["version"] for v in get(owner).get_json()["versions"]] == ["1.10.0", "1.9.0"]


def test_since_gives_only_what_is_newer_and_limit_only_the_newest(owner, folder):
    for version in ("1.2.0", "1.3.0", "1.4.0"):
        release(folder, version, entry())
    assert [v["version"] for v in get(owner, "?since=1.3.0").get_json()["versions"]] == ["1.4.0"]
    assert get(owner, "?since=1.4.0").get_json()["versions"] == []
    assert [v["version"] for v in get(owner, "?limit=2").get_json()["versions"]] == ["1.4.0", "1.3.0"]
    assert len(get(owner, "?since=1.2.0&limit=1").get_json()["versions"]) == 1


def test_something_that_is_not_a_version_is_treated_as_none_remembered(owner, folder):
    release(folder, "1.3.0", entry())
    assert len(get(owner, "?since=dev").get_json()["versions"]) == 1
    assert len(get(owner, "?limit=lots").get_json()["versions"]) == 1


def test_a_file_that_cannot_be_read_is_left_out_and_the_rest_still_comes(owner, folder):
    release(folder, "1.3.0", entry())
    (folder / "1.4.0.json").write_text("{not json", encoding="utf-8")
    release(folder, "1.2.0", entry(), name="1.1.0")                                           # its name and its version disagree
    release(folder, "1.2.5", {"type": "party", "nl": "x", "en": "x"})                         # no entry of a known type
    assert [v["version"] for v in get(owner).get_json()["versions"]] == ["1.3.0"]


def test_no_folder_at_all_is_an_empty_list_not_an_error(owner, folder):
    assert get(owner).get_json()["versions"] == []


def test_a_text_that_is_missing_in_a_language_falls_back_to_english(owner, folder):
    release(folder, "1.3.0", {"type": "new", "en": "Only English"})
    assert get(owner, headers={"X-Lang": "nl"}).get_json()["versions"][0]["entries"][0]["text"] == "Only English"


def test_it_is_for_everybody_who_is_signed_in_and_nobody_else(owner, folder):
    release(folder, "1.3.0", entry())
    assert get(owner).status_code == 200
    anonymous = owner.application.test_client()
    assert get(anonymous).status_code == 401


def test_the_changelog_of_the_repository_is_valid_and_the_image_carries_it():
    """What ships: every file is valid for the script that checks pull requests, and the Dockerfile copies the folder the server reads."""
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import changelog
    assert changelog.validate_all(ROOT) >= 1
    assert "COPY changelog ./changelog" in (ROOT / "Dockerfile").read_text(encoding="utf-8")
