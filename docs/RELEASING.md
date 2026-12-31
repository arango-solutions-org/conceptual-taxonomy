# Releasing

A pushed tag `vX.Y.Z` tests, builds and publishes that version to PyPI through
`.github/workflows/release.yml`, using PyPI trusted publishing. No token is stored in the
repository or on a laptop, and a version cannot reach PyPI without its source being on GitHub.

## Steps

1. Set the version in `pyproject.toml` and in `conceptual_taxonomy/__init__.py`, and add a
   `CHANGELOG.md` entry.
2. Check: `ruff check . && mypy conceptual_taxonomy && pytest -q && scripts/publish.sh --check`.
3. Commit and merge to `master`.
4. Tag that commit and push the tag: `git tag vX.Y.Z && git push origin vX.Y.Z`.

5. Approve the `pypi` deployment on the workflow run, if the environment asks for it (see below).

The workflow refuses a tag on a commit that is not on `master`, a tag that does not match the version
in `pyproject.toml`, or two version numbers that disagree, since a PyPI version cannot be replaced
once uploaded.

## One-time setup on PyPI

Trusted publishing needs the publisher registered by an owner of the PyPI project. The project
exists already, so add it at pypi.org under the project's own settings: Your projects,
`conceptual-taxonomy`, Manage, Publishing, then a GitHub publisher with

| Field | Value |
| --- | --- |
| Owner | `arango-solutions-org` |
| Repository | `conceptual-taxonomy` |
| Workflow | `release.yml` |
| Environment | `pypi` |

Until that is done, the workflow's last step fails with `invalid-publisher` and nothing is
published.

## One-time setup on GitHub

The workflow runs as it is in the tagged commit, so its checks catch mistakes, not someone who
changes them. These two settings are outside the commit:

- **Environment.** Settings, Environments, `pypi`: add yourself or a small team under *Required
  reviewers*, and under *Deployment branches and tags* allow only the tag pattern `v*`. Nothing is
  then published without an approval.
- **Tags.** Settings, Rules, Rulesets, new tag ruleset for `v*`: restrict creations, updates and
  deletions, with repository admins allowed to bypass.

## Fallback: from a laptop

`scripts/publish.sh` uploads with a token from the gitignored `.env`, for when the workflow
cannot run. It refuses unless the commit is on the default branch of the public repository named
in `pyproject.toml` and nothing is uncommitted. `--check` only builds and validates.
