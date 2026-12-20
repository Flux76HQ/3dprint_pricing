# Changelog fragments

A pull request that changes code or build files adds one file here, `changelog.d/<name>.json` (the branch name makes a good `<name>`), saying what
changed **for a person using the app**, in Dutch and English:

```json
{"entries": [
  {"type": "fix", "nl": "Het label past nu op het vel.", "en": "The label now fits the sheet."}
]}
```

- `type` is `new`, `improved` or `fix`. One plain line per language, at most 300 characters, no HTML.
- Work nobody using the app would notice (a refactor, a test, a pipeline change) has the label `no-changelog` instead. A pull request that only changes documentation needs neither.
- Never write a version number here. When the pipeline raises `VERSION` it turns the fragments of the pull requests that earned the number into `changelog/<number>.json` and removes them from this folder.
- `python scripts/changelog.py validate` checks the files; `changelog-check` runs the same on the pull request. Details: `AGENTS.md`, section 6q.
