# Security Backlog

> Living document for security findings that are known but not yet
> remediated. Each entry should have a CVE / advisory ID, an impact
> assessment, and a target date or "won't fix" justification.

## Why this file exists

PR-8 wired up `pip-audit` and `npm audit` into CI as a `security-scan`
job (`.github/workflows/ci.yml`). The job currently runs with
`continue-on-error: true` so it surfaces findings without blocking
merges. Once we triage the first batch of findings, the goal is:

1. Fix or pin every actionable advisory.
2. Document any "accepted risk" entries in this file with a clear
   justification.
3. Flip the CI job to `continue-on-error: false`, turning regressions
   into hard merge blockers.

## Triage status

Last triage: 2026-12-21, after the move to Django 5.2 and Next.js 15.5.

### Backend (`pip-audit` on `server/requirements/production.txt`)

No known vulnerabilities.

### Frontend (`npm audit --omit=dev`)

| Package | Version | Advisory | Severity | Notes / Action | Owner | ETA |
|---|---|---|---|---|---|---|
| zod | < 4.6.6 | [GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) | high | `pending`: memory exhaustion on oversized collections. We use it for forms in the user's own browser only. The fix is a major upgrade (4.6.7) that touches every form | _to decide_ | |

## Entry template

```
| left-pad | 1.3.0 | GHSA-xxxx-xxxx | high | Used only by tooling, no runtime exposure — pinned upstream patch landing in v1.3.1 | Dmytro | 2026-05-01 |
```

## Process

- New finding → add row above with `pending` status.
- Fix shipped → remove the row + reference the PR in the commit message.
- Won't fix → keep the row with status `accepted` and a justification.

## Related

- `.github/workflows/ci.yml` → `security-scan` job
- `readme.md` → "Security Headers (PR-8)" section
- `docs/RAILWAY_SETUP.md` → "Production Logs — JSON (PR-8)" section
