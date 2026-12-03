# github-workflows

Shared GitHub Actions policy and release workflows, maintained once and pinned by consumer repositories.

## Workflows

| Workflow | Purpose |
| --- | --- |
| `pull-request-policy.yml` | Checks Conventional Commit-style PR titles and requires a changed `CHANGELOG.md` for releasable work. |
| `publish-release.yml` | Prepares a versioned release PR (changelog, version, and `uv.lock` when present). Legacy mode also publishes an already merged release; `prepare-only: true` never does. |
| `publish-merged-release.yml` | Publishes the tag and GitHub Release when a `chore(release): X.Y.Z` PR merges. |

## Use

Copy a caller from [`examples/`](examples/), pin `<pinned-sha>`, and keep the
caller responsible for events, permissions, checks, and branch protection.

Release and publish callers pass the same SHA as `workflows-ref`: inside `workflow_call`,
`github.workflow_sha` is the caller's commit, not this repository's.

Release callers dispatch `X.Y.Z` once to open a release PR. It rolls the
changelog, updates `pyproject.toml` or `VERSION`, and, when the repository has
`uv.lock`, runs `uv lock` (no `--upgrade`) and `uv lock --check` so the PR passes
`uv sync --locked`. A re-run reuses an existing `release/vX.Y.Z` branch with the
same content and stops if its content differs. With the
`publish-merged-release.yml` caller, merging that PR publishes the tag and
GitHub Release. Without it, dispatch the same version again after merging.

To publish only after post-merge checks pass for the exact merged commit, call
`publish-merged-release.yml` from a job that `needs:` those checks and pass the
validated commit and version (the caller verifies that it is a merged
`chore(release): X.Y.Z` PR; `validate-prepared` still checks the tree):

Pair that with `prepare-only: true` in the release caller. Then dispatching a
version only prepares its PR: it never tags or publishes, and it refuses a
version that is already tagged or is the merged, untagged release at HEAD
(re-run the post-merge checks instead). Requesting the next version is not
affected. Without the input, the legacy prepare-or-resume behavior is unchanged.

```yaml
publish:
  needs: test
  if: needs.test.outputs.release-version != ''
  permissions:
    contents: write
  uses: dilettacal/github-workflows/.github/workflows/publish-merged-release.yml@<pinned-sha>
  with:
    workflows-ref: <pinned-sha>
    release-sha: ${{ github.sha }}
    release-version: ${{ needs.test.outputs.release-version }}
```

## Development

```sh
pre-commit run --all-files && actionlint && python3 -m unittest discover -s tests -v
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup.
