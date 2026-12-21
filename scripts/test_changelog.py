"""The changelog: fragments written by pull requests, versioned files made when the number is raised, and the notes that go to GitHub.

Real repositories with real merge commits (see `test_bump_version.py`), so what is pinned here is what the workflows do.
"""
import json
import unittest
from pathlib import Path

import bump_version
import changelog
from test_bump_version import RepoTestCase

ENTRY = {"type": "new", "nl": "Nieuw scherm", "en": "A new screen"}


def fragment(*entries) -> str:
    return json.dumps({"entries": list(entries or [ENTRY])}, ensure_ascii=False)


class ValidatingTest(unittest.TestCase):
    def bad(self, data, fragment_of_message):
        with self.assertRaises(ValueError) as caught:
            changelog.validate_entries(data, "x.json")
        self.assertIn(fragment_of_message, str(caught.exception))

    def test_an_entry_with_a_type_and_both_languages_is_valid(self):
        self.assertEqual(changelog.validate_entries({"entries": [ENTRY]}, "x.json"), [ENTRY])

    def test_what_is_not_an_entry_list_is_refused(self):
        for data in (None, [], {}, {"entries": []}, {"entries": "x"}, {"entries": [1]}):
            self.bad(data, "x.json")

    def test_both_languages_are_needed_and_nothing_else(self):
        self.bad({"entries": [{"type": "fix", "en": "Only English"}]}, "one text per language")
        self.bad({"entries": [{**ENTRY, "de": "Neu"}]}, "one text per language")
        self.bad({"entries": [{**ENTRY, "nl": "  "}]}, "nl text is empty")

    def test_the_type_is_one_of_the_three(self):
        self.bad({"entries": [{**ENTRY, "type": "bug"}]}, 'type "bug"')

    def test_a_text_is_one_plain_line_of_limited_length(self):
        self.bad({"entries": [{**ENTRY, "en": "two\nlines"}]}, "one plain line")
        self.bad({"entries": [{**ENTRY, "en": "<b>bold</b>"}]}, "no HTML")
        self.bad({"entries": [{**ENTRY, "nl": "x" * (changelog.MAX_TEXT + 1)}]}, "at most")


class NotesTest(RepoTestCase):
    def release(self, version, day, *entries):
        changelog.write_release(version, day, list(entries or [ENTRY]), self.root)

    def test_the_notes_carry_both_languages_newest_version_first_grouped_by_type(self):
        self.release("1.3.0", "2026-12-01", {"type": "fix", "nl": "Fout opgelost", "en": "Bug fixed"}, ENTRY)
        self.release("1.4.0", "2026-12-05", {"type": "improved", "nl": "Sneller", "en": "Faster"})
        text = changelog.notes("", "owner/repo", "1.4.0", self.root)
        self.assertLess(text.index("## What's new"), text.index("## Wat is er nieuw"))
        english = text[:text.index("## Wat is er nieuw")]
        self.assertLess(english.index("### 1.4.0 (2026-12-05)"), english.index("### 1.3.0 (2026-12-01)"))
        self.assertLess(english.index("**New**"), english.index("**Fixed**"))
        self.assertIn("- A new screen", english)
        self.assertIn("- Fout opgelost", text)
        self.assertNotIn("Full changelog", text)                       # no previous release: nothing to compare with

    def test_only_what_is_newer_than_the_previous_release_is_in_them_and_they_link_the_comparison(self):
        self.release("1.3.0", "2026-12-01")
        self.release("1.10.0", "2026-12-09", {"type": "fix", "nl": "Tien", "en": "Ten"})
        text = changelog.notes("1.9.0", "owner/repo", "1.10.0", self.root)
        self.assertIn("### 1.10.0", text)
        self.assertNotIn("### 1.3.0", text)                            # numerically, not as text: 1.10.0 is after 1.9.0
        self.assertIn("https://github.com/owner/repo/compare/v1.9.0...v1.10.0", text)

    def test_nothing_written_gives_no_notes_so_the_workflow_can_let_github_generate_them(self):
        self.assertEqual(changelog.notes("", "owner/repo", "1.2.3", self.root), "")
        self.release("1.3.0", "2026-12-01")
        self.assertEqual(changelog.notes("1.3.0", "owner/repo", "1.3.0", self.root), "")


class ReleaseNotesTest(RepoTestCase):
    """What the release workflows publish."""

    def test_a_section_somebody_wrote_wins_over_the_generated_text(self):
        changelog.write_release("1.3.0", "2026-12-01", [ENTRY], self.root)
        self.write("CHANGELOG.md", "# Changelog\n\n## v1.3.0\n\n# English\nHand written.\n\n# Nederlands\nMet de hand.\n\n## v1.2.0\n\nOld.\n")
        text = changelog.release_notes("v1.3.0", "1.2.0", "owner/repo", self.root / "CHANGELOG.md", self.root)
        self.assertIn("Hand written.", text)
        self.assertNotIn("A new screen", text)
        self.assertNotIn("Old.", text)

    def test_without_a_section_the_generated_text_is_used_and_a_beta_links_its_own_tag(self):
        changelog.write_release("1.3.0", "2026-12-01", [ENTRY], self.root)
        self.write("CHANGELOG.md", "# Changelog\n")
        text = changelog.release_notes("v1.3.0-beta.1", "1.2.0", "owner/repo", self.root / "CHANGELOG.md", self.root)
        self.assertIn("- A new screen", text)
        self.assertIn("compare/v1.2.0...v1.3.0-beta.1", text)

    def test_with_neither_there_is_nothing_and_the_command_refuses(self):
        self.assertEqual(changelog.release_notes("v1.3.0", "1.2.0", "owner/repo", self.root / "missing.md", self.root), "")
        old = changelog.sys.argv
        changelog.sys.argv = ["changelog.py", "release-notes", "--tag", "v1.3.0", "--file", str(self.root / "missing.md")]
        try:
            with self.assertRaises(ValueError) as caught:
                changelog.main()
        finally:
            changelog.sys.argv = old
        self.assertIn("No release notes for v1.3.0", str(caught.exception))


class ValidatingTheTreeTest(RepoTestCase):
    def test_a_versioned_file_names_its_version_and_has_a_day(self):
        self.write("changelog/1.3.0.json", json.dumps({"version": "1.4.0", "date": "2026-12-01", "entries": [ENTRY]}))
        with self.assertRaises(ValueError) as caught:
            changelog.validate_all(self.root)
        self.assertIn('"version" must be 1.3.0', str(caught.exception))

    def test_a_broken_fragment_is_found(self):
        self.write("changelog.d/x.json", "{not json")
        with self.assertRaises(ValueError) as caught:
            changelog.validate_all(self.root)
        self.assertIn("not readable JSON", str(caught.exception))

    def test_a_good_tree_is_counted(self):
        self.write("changelog.d/x.json", fragment())
        self.write("changelog/1.3.0.json", json.dumps({"version": "1.3.0", "date": "2026-12-01", "entries": [ENTRY]}))
        self.assertEqual(changelog.validate_all(self.root), 2)

    def test_a_version_is_written_once(self):
        changelog.write_release("1.3.0", "2026-12-01", [ENTRY], self.root)
        with self.assertRaises(ValueError):
            changelog.write_release("1.3.0", "2026-12-02", [ENTRY], self.root)


class PullRequestTest(RepoTestCase):
    """What the `changelog` job says about a pull request into beta."""

    def pull_request(self, files, labels=()):
        self.git("checkout", "-q", "-b", "feature", "beta")
        for path, text in files.items():
            self.write(path, text)
        self.commit("work")
        return changelog.check_pull_request("beta", list(labels))

    def refused(self, files, labels=()):
        with self.assertRaises(ValueError) as caught:
            self.pull_request(files, labels)
        return str(caught.exception)

    def test_code_without_a_fragment_is_refused_and_the_message_says_how_to_fix_it(self):
        message = self.refused({"backend/app.py": "x = 2\n"})
        self.assertIn("changelog.d/<name>.json", message)
        self.assertIn("no-changelog", message)

    def test_code_with_a_fragment_passes(self):
        self.assertIn("1 changelog fragment", self.pull_request({"backend/app.py": "x = 2\n", "changelog.d/x.json": fragment()}))

    def test_the_label_no_changelog_passes_work_nobody_would_notice(self):
        self.assertIn("no-changelog", self.pull_request({"backend/app.py": "x = 2\n"}, ["no-changelog"]))

    def test_documentation_alone_needs_nothing(self):
        self.assertIn("documentation", self.pull_request({"README.md": "changed\n"}))

    def test_a_fragment_that_is_wrong_is_refused_even_with_the_label(self):
        message = self.refused({"backend/app.py": "x = 2\n", "changelog.d/x.json": fragment({"type": "new", "en": "Only English"})}, ["no-changelog"])
        self.assertIn("one text per language", message)


class CollectingTest(RepoTestCase):
    """`bump_version.py` turns fragments into `changelog/<version>.json` when it raises the number."""

    def shipped(self, version):
        return json.loads((self.root / "changelog" / f"{version}.json").read_text(encoding="utf-8"))

    def test_the_fragment_of_a_merged_pull_request_becomes_its_versioned_file_and_goes_away(self):
        self.merge(1, {"backend/app.py": "x = 2\n", "changelog.d/one.json": fragment()})
        self.bump()
        self.assertEqual(self.version(), "1.3.0")
        data = self.shipped("1.3.0")
        self.assertEqual((data["version"], data["entries"]), ("1.3.0", [ENTRY]))
        self.assertRegex(data["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertFalse((self.root / "changelog.d/one.json").exists())

    def test_every_number_raised_in_one_run_gets_the_fragments_of_its_own_pull_request(self):
        other = {"type": "fix", "nl": "Opgelost", "en": "Fixed"}
        self.merge(1, {"backend/app.py": "x = 2\n", "changelog.d/one.json": fragment()})
        self.merge(2, {"backend/app.py": "x = 3\n", "changelog.d/two.json": fragment(other)})
        self.bump()
        self.assertEqual(self.version(), "1.4.0")
        self.assertEqual(self.shipped("1.3.0")["entries"], [ENTRY])
        self.assertEqual(self.shipped("1.4.0")["entries"], [other])

    def test_a_pull_request_without_a_fragment_leaves_its_number_without_a_file(self):
        self.merge(1, {"backend/app.py": "x = 2\n"})
        self.bump()
        self.assertEqual(self.version(), "1.3.0")
        self.assertFalse((self.root / "changelog").exists())

    def test_a_fragment_of_a_documentation_merge_goes_with_the_next_number(self):
        self.merge(1, {"README.md": "changed\n", "changelog.d/docs.json": fragment({"type": "improved", "nl": "Uitleg", "en": "Help"})})
        self.merge(2, {"backend/app.py": "x = 2\n", "changelog.d/code.json": fragment()})
        self.bump()
        self.assertEqual({e["en"] for e in self.shipped("1.3.0")["entries"]}, {"Help", "A new screen"})

    def test_a_fragment_that_came_after_the_last_number_goes_with_the_last_one_because_nobody_would_count_it_again(self):
        self.merge(1, {"backend/app.py": "x = 2\n", "changelog.d/code.json": fragment()})
        self.merge(2, {"README.md": "changed\n", "changelog.d/docs.json": fragment({"type": "improved", "nl": "Uitleg", "en": "Help"})})
        self.bump()
        self.assertEqual({e["en"] for e in self.shipped("1.3.0")["entries"]}, {"A new screen", "Help"})
        self.assertFalse((self.root / "changelog.d/docs.json").exists())

    def test_the_text_that_is_there_when_the_number_is_raised_counts(self):
        self.merge(1, {"backend/app.py": "x = 2\n", "changelog.d/one.json": fragment()})
        self.write("changelog.d/one.json", fragment({"type": "new", "nl": "Verbeterd", "en": "Corrected"}))
        self.commit("a typo")
        self.bump()
        self.assertEqual(self.shipped("1.3.0")["entries"][0]["en"], "Corrected")

    def test_a_fragment_that_is_wrong_is_left_with_a_warning_and_the_number_is_still_raised(self):
        self.merge(1, {"backend/app.py": "x = 2\n", "changelog.d/one.json": fragment({"type": "new", "en": "Only English"})})
        self.bump()
        self.assertEqual(self.version(), "1.3.0")
        self.assertFalse((self.root / "changelog").exists())
        self.assertTrue((self.root / "changelog.d/one.json").exists())

    def test_a_fragment_that_was_left_is_picked_up_by_the_next_number_once_it_is_corrected(self):
        self.merge(1, {"backend/app.py": "x = 2\n", "changelog.d/one.json": fragment({"type": "new", "en": "Only English"})})
        self.bump()
        self.commit("Version 1.3.0")
        self.write("changelog.d/one.json", fragment())
        self.commit("corrected")
        self.merge(2, {"backend/app.py": "x = 3\n"})
        self.bump()
        self.assertEqual(self.version(), "1.4.0")
        self.assertEqual(self.shipped("1.4.0")["entries"], [ENTRY])


class PushingTheChangelogTest(RepoTestCase):
    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote.git"
        self.git("init", "-q", "--bare", "-b", "beta", str(self.remote))
        self.git("remote", "add", "origin", str(self.remote))
        self.git("push", "-q", "-u", "origin", "beta")

    def test_the_versioned_file_and_the_removal_of_the_fragment_are_in_the_version_commit(self):
        self.merge(1, {"backend/app.py": "x = 2\n", "changelog.d/one.json": fragment()})
        self.git("push", "-q", "origin", "beta")
        self.assertEqual(self.bump("--push", "beta"), 0)
        files = self.git("show", "--name-status", "--format=", "beta", cwd=self.remote).split("\n")
        self.assertEqual(sorted(line for line in files if line), ["A\tchangelog/1.3.0.json", "D\tchangelog.d/one.json", "M\tVERSION"])
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.bump("--push", "beta")                                                   # run again: nothing is counted twice
        self.assertEqual(self.git("rev-list", "--count", "beta", cwd=self.remote).strip(), self.git("rev-list", "--count", "HEAD").strip())


if __name__ == "__main__":
    unittest.main()
