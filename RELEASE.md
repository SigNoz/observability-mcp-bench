# Releasing

## Versions

- The version is `version` in [`pyproject.toml`](pyproject.toml), with no `v` prefix: `1.0.0`.
  [`uv.lock`](uv.lock) records the same version and moves with it.
- The git tag and GitHub release are the version with a `v` prefix: `v1.0.0`.

## Steps

1. Run the [pre-release](.github/workflows/pre-release.yaml) workflow with the version, e.g.
   `1.1.0`. It opens a `chore: pre-release v<version>` PR that sets the version in
   `pyproject.toml` and `uv.lock` and adds the `CHANGELOG.md` entry from the commits since the
   last release's tag.
2. Review that PR. A workflow opened it, so its checks wait for you: select **Approve workflows
   to run** on the PR, and merge once `check` passes. If `main` moves before you merge, run the
   workflow again with the same version: it rebuilds the PR on the new `main`, with the new
   commits in the entry.
3. [Create the release](https://github.com/SigNoz/observability-mcp-bench/releases/new) in the
   GitHub UI: tag `v<version>` on the merge commit, title `v<version>`, generated release notes.
   Publish it.

No workflow runs on the tag: the repository publishes no image, binary or package.
