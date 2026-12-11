# Git branching strategy

This repository uses a lightweight Git Flow model.

> **Status (December 2026).** The `develop` branch has **not** been created.
> All work branches from `main` and comes back into `main` through a pull
> request that is squash-merged (see [Pull requests and squash-merge](#pull-requests-and-squash-merge)).
> The `develop` flow below is the plan for when a staging server exists.

## Branches

| Branch | Purpose | Deploy target |
|--------|---------|---------------|
| `main` | Production-ready code. Matches what runs on **hco-study.com**. | Production VPS |
| `develop` | Integration branch for v2 work (blockchain, admin, reporting, frontend). | Dev/staging (when available) |
| `feature/*` | One branch per feature. Merge into `develop` via PR. | Local / dev only |
| `hotfix/*` | Urgent production fixes. Merge into `main`, then back into `develop`. | Production VPS |

## Tags

| Tag | Commit | What it marks |
|-----|--------|---------------|
| `v1.0.0-study` | `7246729` | Frozen study platform before the participation API work. |
| `v2.0.0-platform` | `15c60bf` | Platform merge, PRs #1 to #9: JSON-native challenge data, identity binding, public `/v1` API, participation windows, embed widget, i18n, accessibility and production config. |

Both are annotated tags on `main`. A `v1.0.1` tag for the live pilot was
planned but never created. Before tagging a production deploy, check which
commit the VPS actually runs (`git -C ~/HCO rev-parse HEAD` on the server) and
tag that commit.

## Workflow

### Pull requests and squash-merge

This is how changes reach `main` today. One branch per change, one PR per branch:

```bash
git fetch origin
git checkout -b fix/short-description origin/main
# work, commit; run ruff, backend pytest, frontend vitest and the build
git push -u origin fix/short-description
gh pr create --base main            # title = the squash commit subject
gh pr checks <pr> --watch           # CI (.github/workflows) must be green
gh pr merge <pr> --squash           # one commit on main: "<title> (#<pr>)"
git push origin --delete fix/short-description
git checkout main && git pull --ff-only
git branch -D fix/short-description
```

- Rebase a branch onto the latest `origin/main` before opening its PR. For a
  branch stacked on one that was just squash-merged, rebase only its own
  commits: `git rebase --onto origin/main <old-parent-commit> <branch>`.
- Do not merge on red CI or with unresolved conflicts.
- Squash-merge only; `main` has no merge commits from PRs.

### Start a new feature (once `develop` exists)

```bash
git checkout develop
git pull origin develop
git checkout -b feature/my-feature
# work, commit, push
git push -u origin feature/my-feature
# open PR: feature/my-feature → develop
```

### Ship a production hotfix (during pilot)

```bash
git checkout main
git pull origin main
git checkout -b hotfix/short-description
# fix, commit, push
# PR: hotfix/* → main
# deploy main on production VPS
# merge main into develop (or cherry-pick the fix)
git tag -a v1.0.x -m "Describe the hotfix"
git push origin v1.0.x
```

### Release v2 to production

When `develop` is stable:

```bash
# PR: develop → main
git checkout main && git pull
git tag -a v2.0.0 -m "Release notes"
git push origin v2.0.0
# deploy main on production VPS
```

## Planned feature branches (v2)

Create these from `develop` when work starts:

- `feature/blockchain-layer` — attestation / on-chain layer
- `feature/admin-panel` — admin UI and auth
- `feature/reporting-analytics` — exports, stats, dashboards
- `feature/frontend-v2` — UI redesign
- `feature/participation-api-v1` — verification API (rebase on `develop` before continuing)

## Production deploy (VPS)

Production always tracks **`main`**:

```bash
cd ~/HCO
git fetch origin
git checkout main
git pull origin main
docker compose up --build -d
```

## Dev / staging deploy (future)

When a dev server exists, deploy **`develop`** there with a **separate database volume** — never share pilot data with experiments.

## Commit message prefixes

- `feat:` new feature
- `fix:` bug fix
- `chore:` tooling, docker, deps
- `docs:` documentation only
- `refactor:` code change without behavior change

## Rules

1. Do not build large features directly on `main`.
2. Keep pilot/production on `main` stable while collecting human data.
3. One feature per branch; merge through PR when possible.
4. Tag production deploys on `main`.
5. Never force-push `main`.
