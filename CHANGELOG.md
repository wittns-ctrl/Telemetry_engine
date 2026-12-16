# Changelog

All notable changes to Lectio. The website and API are deployed continuously
from `main`; the Windows agent is versioned and released on GitHub.

Format based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## Agent 1.9.2 — 2026-12-16

### Fixed
- **Processor speed is the live speed.** It used to always show the rated
  speed (1.70 GHz on a test laptop), because Windows' `CurrentClockSpeed`
  doesn't change on most current chips. The agent now scales the rated speed
  by Windows' "% Processor Performance" counter, as Task Manager does, and
  reads it every 5 seconds instead of every 15.
- **No impossible network speeds after sleep.** After Modern Standby the
  traffic downloaded meanwhile was divided by only the few seconds the agent
  was awake, giving readings like 4,188 Mbps on a 1,201 Mbps Wi-Fi link. Rates
  now use the longer of the wall-clock and monotonic gaps, and any reading
  faster than the adapter's link allows is left out.

## Server — unreleased

### Added
- **Lectio becomes a subscription (Paddle).** One plan, $5/month or $50/year,
  up to 3 PCs, with a 14-day free trial and no card needed. Approved designs:
  pricing page B (monthly and yearly side by side), sidebar trial card B,
  Settings > Billing A (plan, card, receipts, cancel) and paused banner A.
  Without a trial or plan the account is read-only: readings sent are
  accepted but not stored, alerts and offline alerts stop, Lectio AI and fixes
  answer 402; after 30 days the PCs and their data are removed (the agent is
  told, as when a PC is removed on the website). Deleting an account cancels
  its plan at Paddle. Everything is behind `BILLING_ENABLED` (off by default);
  owners never pay. New Terms section, refund policy page (/refunds) and
  Privacy Policy lines on Paddle. Paddle checkout allowed in the site's CSP.
- **Owner page** (approved design A + C, without the sign-ups chart): four
  totals (accounts, online now, PCs reporting, active this week) and every
  account with its join date, last use, PCs and agent versions, with search,
  "Online only" and a summary panel. `GET /owner/overview`. Only the verified
  emails in `OWNER_EMAILS` see it (everyone else, admins included, gets 404);
  it never shows readings, location, apps, alerts or logs.
- The website notes when each account last used it (the time only, at most
  once a minute, `user_activity`); "online" means used in the last 5 minutes.
  Deleted with the account.
- Privacy Policy: mentions the last-use time, the owner page and the
  installed-apps list sent by agent 1.9.0.

## Agent 1.9.1 — 2026-12-15

### Changed
- **Updates on slow or patchy connections.** The download of a new version
  no longer has a 10-minute limit (a PC on a slow connection never finished
  it); it stops only if nothing arrives for 3 minutes, and keeps what it has
  so the next try carries on from there instead of starting again.
- **A failed update check is tried again after 30 minutes**, not 6 hours
  (a PC that was asleep or offline at check time waited all day).
- Agents before 1.9.1 still update the old way, so a PC with a very slow
  connection may need 1.9.1 installed by hand once.

## Agent 1.9.0 — 2026-12-15 (deploy the API first)

### Added
- **Apps using the most space.** The agent sends every installed app with the
  size Windows records for it (what Settings > Apps shows: no hidden parts or
  updates), a minute after it starts and then once a day, and within seconds
  of "Check now" on the website. Names, publishers, sizes and install dates
  only; nothing is removed.

## Server — 2026-12-15

### Added
- **My PCs → Storage tab** (approved design A): the PC's apps by size, with
  search, sorting, "Show all" and "Check now". `GET /devices/{id}/apps`,
  `POST /devices/{id}/apps/check`, `POST /agent/apps`; the latest list is kept
  per PC (`installed_apps`) and deleted with the PC or the account.
- **Home → "Is my storage OK?"** (approved design C) names the biggest apps
  when the drive is nearly full (the biggest one otherwise), with "See all
  apps" and "How to remove an app".

## Server — 2026-12-07

### Changed
- **Far fewer "stopped reporting" emails.** A PC on a bad connection sent two
  emails for every short drop (16 in a day). Now the email waits until the PC
  has been silent for 20 minutes (`OFFLINE_EMAIL_AFTER_MINUTES`), at most one
  goes out per PC every 6 hours (`OFFLINE_EMAIL_EVERY_HOURS`), and "back
  online" is sent only after an emailed outage of more than an hour
  (`BACK_ONLINE_EMAIL_AFTER_MINUTES`). The website still shows the PC offline
  after 5 minutes and logs every outage.

## Agent 1.8.0 — 2026-12-02 (deploy the API first)

### Changed
- **AI scripts can now actually fix things** (before, the rules left them able
  only to look):
  - free disk space: `Clear-OldTempFiles` (temporary files older than a day,
    for every user and Windows), `Clear-RecycleBins` (empties every Recycle
    Bin) and Windows' own component cleanup;
  - free memory or CPU: close **one** named program that's the cause
    (`Stop-Process -Name 'chrome'`), never a part of Windows. The AI is given
    the PC's busiest programs so it can name the right one.
- **Warnings before anything that can't be undone:** the website shows a red
  "Closes chrome" or "Empties the Recycle Bin" label, and the Allow box on the
  PC starts with a WARNING line telling the person to save their work.
- **A failed step no longer stops the whole script:** the rest still runs and
  the result says which step didn't work.
- An agent older than 1.8.0 refuses these new scripts ("This PC refused the
  script"); it updates itself within 6 hours of the release.

## Agent 1.7.1 — 2026-12-01

### Changed
- **Shutdowns are never held up long:** the goodbye to the server gives up
  after 10 seconds (was 30) and Windows waits at most 15; the note on disk
  covers a goodbye that didn't get through.
- **Automatic roll-back:** an updated version must run for 5 minutes. If it
  fails to start 3 times in a row, the agent goes back to the version it
  replaced and never installs the failing one again (a newer fix still is).

### Added (server)
- **Nightly encrypted database backups** (GitHub Actions, kept 30 days) and a
  restore script; see docs/backup-restore.md.

## Agent 1.7.0 — 2026-12-01 (deploy the API first)

### Added
- **Show all programs.** The "Top programs right now" card on Home has a
  "Show all programs" link: the card grows to list every program running on
  the PC, live, with search and sortable columns ("Show fewer programs" folds
  it back). The PC sends its full list every 5 seconds only while someone has
  it open, for at most a minute after the last request; it's shown live and
  never stored. Only names and processor, memory and disk use are sent.

## Agent 1.6.2 — 2026-12-01 (deploy the API first)

### Fixed
- **Normal shutdowns raised "went offline without warning" alerts and
  emails.** The agent had only 3 seconds to tell the server, and on a slow
  connection the goodbye rarely arrived. Now:
  - it asks Windows for the pre-shutdown notice and waits up to 30 seconds;
  - it also says goodbye as Windows signs out, which comes first in every
    shutdown, including Fast Startup (which gives services only ~2 seconds);
  - it writes the goodbye to disk first; one that didn't get through is sent
    when the PC is back, and the server closes that alert as "shut down
    normally" and marks it read.
- The server keeps a shutdown or sleep goodbye for 2 minutes, so a last
  check-in as Windows closes doesn't cancel it; a PC that keeps reporting
  for 30 seconds after one shows as online again.

## Agent 1.6.1 — 2026-12-01

### Added
- **Update notifications.** After the agent updates (by itself or by hand), a
  Windows notification on the PC says "Lectio was updated to 1.6.1", and every
  open page of the owner's account shows a notice in the corner. The update
  stays in Logs as before.

### Fixed
- An agent update was compared with a cached copy of the PC, so it could be
  missed or logged several times; it's now recorded exactly once.

## Agent 1.6.0 — 2026-11-30

### Added
- **Automatic updates.** Every 6 hours the agent checks GitHub's latest
  release. A newer version is installed by itself, only if it carries a
  signature (`lectio-agent.exe.sig`) made with Lectio's private release key for
  exactly that version and file; tampered, unsigned or older releases are
  refused. The service restarts on the new version about 10 seconds later;
  readings waiting on the PC are kept. `"auto_update": false` in agent.json
  turns it off. Agents before 1.6.0 need this release installed by hand once.

## Agent 1.5.2 — 2026-11-30

### Fixed
- **Catching up stalled on a slow connection (1.5.1):** when each upload took
  as long as the 5-second reading interval, only new readings were sent and
  the saved ones never went. Now every upload carries the newest reading plus
  up to 99 of the oldest saved ones, so the dashboard stays live and a backlog
  of thousands of readings clears in minutes.

## Agent 1.5.1 — 2026-11-30 (deploy the API first)

### Changed
- **Back online after an outage:** the newest reading is sent first, so the
  dashboard is live at once; the readings saved while offline follow behind
  it, oldest first. Each upload says how many are still waiting.
- The website shows "back online and catching up" (with how many readings
  are left) instead of "stopped reporting", and old readings arriving late
  no longer replace the live ones on screen.

## Agent 1.5.0 — 2026-11-30 (deploy the API first)

### Added
- **PC removed on the website:** the agent is told the next time it checks in,
  stops sending, and asks the person at the PC (Windows Yes/No box) whether to
  uninstall itself. No keeps it installed but idle until it's linked again.
- **`lectio-agent uninstall`** asks whether to remove the PC from the Lectio
  account too (`-keep-account` to skip the question).
- **Settings on every check-in:** switching location on or off on the website
  reaches the PC within seconds instead of at the next 2-minute poll.

### Server and website (same release)
- One reading a minute is saved (each PC about 23 MB); every reading is still
  checked for alerts and shown live.
- PC status (agent stopped, shut down, asleep, offline) with a banner and grey
  "Paused" readings; an internet / server-down strip on every page.
- Alerts: read state, Mark all as read, "still happening" or "stopped, lasted"
  on each alert, cause and fix for stopped alerts.
- Logs page under Advanced: filters, search, download as a spreadsheet, and
  zipped daily archives kept 90 days.
- Settings apply at once on every open page; My PCs Refresh reloads everything.

## Agent 1.3.0 — 2026-11-28 (deploy the API first)

### Added
- **Activity log** page: sign-ins, alerts opened and closed, fixes, PCs linked
  or removed, agent updates and daily checks, grouped by day with filters.
  Entries expire automatically after 7 days.
- **Fix button** on every alert (pop-up, alerts window, My Devices, Activity):
  opens the alert with the suggested ways to solve it.
- **Daily check**: at 8 pm (or on the next start) the agent asks for the day's
  health report: a score out of 100, what was found and a numbered to-do list,
  with a Windows notification linking to it. Reports are kept 30 days.
- **Offline alert:** a PC silent for 5 minutes without shutting down, sleeping
  or stopping the agent normally raises a critical alert and emails the owner;
  a second email follows when it's back (`OFFLINE_ALERT_MINUTES`, 0 = off).
- **Unexpected shutdowns:** after a restart the agent reads Windows' record
  (Kernel-Power 41: blue screen, power button held, power lost) and the
  Dashboard shows the story in order with "Run a full scan". Kept 30 days.
- **Solve with AI** (design A) on every alert: Lectio AI writes a short
  PowerShell script with plain steps; you can read the exact script and send
  it to the PC. Off until switched on per PC (My Devices); every script must
  pass the same strict checker on the server and the agent (only listed
  commands; no downloads, deleting, closing programs, security settings,
  accounts or Lectio), and someone at the PC must read it and click Yes
  ("No" is the default). Scripts are kept 30 days.

### Changed
- AI advice now uses `gemini-3.1-flash-lite` (answers in 1–3 s) with
  `gemini-3-flash-preview` as a fallback; the retired model returned nothing.
- Storage: readings are stored in a MongoDB time-series collection (about 85%
  smaller), empty fields are no longer saved, and the agent gzip-compresses
  uploads of 1 KB or more (the API unpacks them, capped at 8 MB).

## Agent 1.2.0 — 2026-11-28 (with the API and website of the same day)

### Added
- **PC location on the map**, off until the owner switches it on per PC (My
  Devices), visible only to them. Exact position from Windows Location,
  re-checked every 2 minutes and sent when the PC moves more than about 100 m.
- **Approximate location** from the PC's internet address when Windows Location
  can't give one, looked up in DB-IP's database on Lectio's own server.
- Location history kept 30 days; switching off, deleting the PC or the account
  deletes it.
- Privacy policy covers location and the antivirus report.

## Agent 1.1.0 — 2026-11-27

### Added
- **Malware detection** with Microsoft Defender: protection status, definitions
  age, last scans and the threats found in the last 30 days; programs using
  Windows names from outside Windows' folders.
- 8 security alerts, a **Security tab** (design D), an "Is it safe?" summary
  question and a shield per PC on My Devices.
- Fixes: quick scan, update definitions, full scan, remove threats.
- **Windows notifications** on the PC for critical alerts, with an "Open
  dashboard" button that opens that alert's fixes and diagnosis.

### Changed
- **Alert rules rebuilt from reference thresholds**: 50 hardware rules (58 with
  security), each with sources ([docs/alert-thresholds.md](docs/alert-thresholds.md)).
- Hardware errors (WHEA) are counted over the last 24 hours, not all time.

### Security
- Content-Security-Policy and other security headers on the website.
- API documentation hidden in production.
- The sign-in rate limit now identifies visitors correctly behind Render and Vercel.

## Agent 1.0.3 — 2026-11-26

### Fixed
- Updating an installed agent failed with "Access is denied"; the service is now
  stopped before its program is replaced.
- A PC set up by an older build moves to the server its new agent was built for.

## Website and API — 2026-11-26

### Changed
- The website reaches the API through its own address (`/api/*` on Vercel), so
  the sign-in cookie is first-party and a reload keeps you signed in.
- Every page address loads the app (password-reset and verification links in
  emails returned 404 before).
- Email is sent through SendLiberty.
- Removed the unused "Continue with Apple" button.
- `APP_ENV` and `FRONTEND_URL` are read forgivingly (any case, trailing slash).

## Agent 1.0.2 — 2026-11-26

First public release, built for the live API.

## Earlier — 2026-11-12 to 2026-11-25

- Go agent running as a Windows service, with an offline buffer.
- Plain-language dashboard summary, alerts window with "How to fix", offline notice.
- Hourly and daily summaries; raw readings kept 7 days.
- Redis for shared state across API servers.
- Fixes chosen on the website and carried out by the agent, with fix levels and undo.
- Email codes at sign-up, hardened sign-in, account deletion.
- Production refuses to start with unsafe settings.
