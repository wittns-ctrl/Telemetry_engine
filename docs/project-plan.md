# Project plan

**Project:** Lectio · **Owner:** the Lectio team · **Updated:** 28 November 2026

## 1. Objective

Give non-technical Windows users early, plain-language warning about their PCs'
health and security, and safe ways to fix problems, for free.

## 2. Phases (from the project history: 156 commits)

| Phase | Dates | Delivered |
| --- | --- | --- |
| 1. Foundations | 5–25 Aug 2026 | FastAPI backend, MongoDB, sign-in, WebSocket live stream, anomaly engine, tests |
| 2. Launch blockers | 7–14 Nov | auth flow, agent ingest, Google sign-in, landing page redesign |
| 3. App redesign | 13–19 Nov | light then black-sidebar app, Plus Jakarta Sans, map, alert emails, rate limits, safe remote fixes, one-file Go agent |
| 4. MVP hardening | 22–26 Nov | email codes, token handling, plain-language Home, offline notice, Render + Vercel + Atlas + Upstash deployment, agent downloads via GitHub releases |
| 5. Safety and security | 27 Nov | 55 sourced alert rules, security headers, rate limiting behind proxies, PC notifications, Defender malware detection |
| 6. Location | 28 Nov | opt-in exact and approximate location |
| 7. Release 1.3 | 28 Nov | activity log (7 days), Fix on every alert, AI that answers (Gemini 3.1 Flash-Lite), daily check, storage savings (time-series, gzip), offline alert + email, unexpected-shutdown reports, Solve with AI |

## 3. Work streams

| Stream | Scope | Docs |
| --- | --- | --- |
| Agent (Go) | collectors, uploader, fixes, notifications, location, daily check, incidents, AI scripts | [agent-release.md](agent-release.md) |
| API (Python) | ingest, alerts, AI, fixes, reports, offline watch | [api.md](api.md), [architecture.md](architecture.md) |
| Website (React) | landing, auth, app | [ui-design.md](ui-design.md) |
| Operations | Render, Vercel, Atlas, Upstash, secrets, backups | [deployment.md](deployment.md), [runbook.md](runbook.md), [backup-restore.md](backup-restore.md) |
| Quality | automated tests, release checklist | [test-plan.md](test-plan.md) |
| Security and legal | assessment, incident response, legal checklist | [security-assessment.md](security-assessment.md), [legal-checklist.md](legal-checklist.md) |

## 4. Current status

- Website, API and agent 1.3.0 released; live checks pass (health, new endpoints, gzip uploads, site bundle, release hash).
- Tests: backend ~710, Go agent all packages, frontend build and lint.

## 5. Next steps

| # | Task | Owner |
| --- | --- | --- |
| 1 | Set `GEMINI_MODEL=gemini-3.1-flash-lite` on Render (or remove it) | owner |
| 2 | Confirm Atlas runs MongoDB 7+ (time-series storage) | owner |
| 3 | Rotate the SendLiberty key and the Atlas password | owner |
| 4 | End-to-end checks signed in: offline email, Solve with AI on a real PC, first 8 pm report | team |
| 5 | Code-sign the agent | team |
| 6 | Paid hosting plan (no sleeping API) before inviting many users | owner |
| 7 | Roadmap items: startup-program watch, battery health, shared accounts | team |

## 6. Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| Free API plan sleeps | missed offline alerts when no PC is online | paid plan; agents keep it awake while online |
| AI writes an unsafe script | harm to a PC | strict checker on server and agent, PC approval with the exact script, opt-in per PC |
| Unsigned agent | users put off by SmartScreen | code-signing certificate |
| Email limits (~200/day) | missed emails | own domain on SendLiberty |
| Exposed secrets (earlier) | account takeover | rotate keys (step 3) |
