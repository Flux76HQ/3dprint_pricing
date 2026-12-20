# Changelog

The release notes of every release, a beta included. **English first, Dutch second**, both complete
(App-Guidance `project-baseline.md` section 5). One `## vX.Y.Z` section per version (a prerelease:
`## vX.Y.Z-beta.N`), newest on top; `python scripts/release_notes.py vX.Y.Z --check` prints it, and
the `docker` workflow publishes it as the body of the GitHub Release and fails without it.
A promotion carries every version merged into `beta` since the last stable release, so its section
describes the whole step ("since the previous stable version"), not only the last pull request.
Releases before this file: see [GitHub Releases](https://github.com/Flux76HQ/3dprint_pricing/releases).

