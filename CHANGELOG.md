# Changelog

All notable changes to these reusable GitHub Actions workflows are recorded here.

## [Unreleased]

### Added

- `publish-release.yml` accepts optional `prepare-only` (default `false`). When `true`, a dispatch only prepares the release PR: it never tags or publishes, and refuses a version that is already tagged or is the merged untagged HEAD release, so a caller's validated `publish-merged-release.yml` job stays the only publisher. Without it, behavior is unchanged.

- `publish-merged-release.yml` accepts optional `release-sha` and `release-version` inputs, so a caller can publish only after its own checks pass for that exact merged commit (for example a `needs:` job after post-merge tests). Without them, the `pull_request.closed` behavior is unchanged.

### Fixed

- Release preparation updates `uv.lock` when present (`uv lock`, then `uv lock --check`, no `--upgrade`) and commits it with the changelog and version, so release PRs pass `uv sync --locked`. Repositories without `uv.lock` (including `VERSION` repositories) do not install uv and are unchanged. A failed lock stops before anything is pushed.
- Re-running preparation reuses an existing `release/vX.Y.Z` branch when its content matches instead of failing on the new commit SHA; different content still stops.
- Merged-release publication resumes on retry: an existing tag on the release commit and an existing GitHub Release are reused instead of failing; a tag on another commit still stops for manual recovery.

## [0.1.2] - 2026-10-31

### Added

- Reusable `publish-merged-release.yml` so consumer repositories publish the tag and GitHub Release when the release PR merges, without a second dispatch.

## [0.1.1] - 2026-10-31

### Fixed

- Check out release scripts at the caller-pinned `workflows-ref`; `github.workflow_sha` is the caller's commit under `workflow_call`.
- Grant `pull-requests: write` in the release caller example.

## [0.1.0] - 2026-10-31

### Added

- Reusable pull request policy and manual release workflows.

### Fixed

- Prepare releases through a pull request before publishing their tag and GitHub Release.
- Publish the tag and GitHub Release automatically when a release PR merges.
