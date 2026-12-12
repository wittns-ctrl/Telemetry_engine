# Requirements specification

**Product:** Lectio, free PC health, security and location monitoring for Windows
**Version:** 1.3 (website, API and agent 1.3.0), 28 November 2026
**Related:** [product-spec.md](product-spec.md) (why and for whom), [user-flows.md](user-flows.md),
[ui-design.md](ui-design.md), [architecture.md](architecture.md), [api.md](api.md)

Each requirement has an id, the requirement, how to tell it's met (acceptance),
and its status. "Done" means built, tested automatically and released or
ready to release (see [test-plan.md](test-plan.md)).

## 1. Scope

Lectio has three parts:

| Part | Runs on | Job |
| --- | --- | --- |
| Windows agent (`lectio-agent.exe`) | each monitored PC, as a Windows service | reads the PC's health and security, sends it, carries out approved fixes, shows notifications |
| API | Render (FastAPI, MongoDB Atlas, Upstash Redis) | stores readings, raises alerts, explains and fixes them, sends emails |
| Website | Vercel (React) | the landing page, sign-in, and the signed-in app |

Users: people with one or a few Windows PCs who are not technical, and the
person who looks after PCs for a family or small office ([product-spec.md](product-spec.md) §2).

## 2. Functional requirements

### 2.1 Accounts and sign-in

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| ACC-1 | Sign up with name, email and password; the email is confirmed with a 6-digit code | an account can't sign in until the code is entered; wrong or expired codes are refused | Done |
| ACC-2 | Sign in with email and password, or with Google | both open the dashboard; a reload keeps you signed in | Done |
| ACC-3 | Reset a forgotten password by emailed link | the link works once and expires | Done |
| ACC-4 | Delete the account (asks for the password) | every PC, reading, alert, report and log entry of the account is erased at once | Done |
| ACC-5 | Repeated failed sign-ins are slowed down (rate limit per visitor) | the 11th attempt in a minute is answered 429 | Done |

### 2.2 Linking and running the agent

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| AG-1 | Download one `lectio-agent.exe` from the website | the download is the latest GitHub release | Done |
| AG-2 | Running it installs a Windows service, asks for the Lectio sign-in and a PC name, and links the PC | the PC appears on the dashboard within a minute | Done |
| AG-3 | Read the PC's health every 5 s (processor, graphics, memory, drives, power, network, busiest programs) | readings arrive on the dashboard within 10 s | Done |
| AG-4 | Keep readings on the PC while offline (up to 7 days) and send them later, never twice | a resent batch is recognised as duplicates | Done |
| AG-5 | Compress uploads of 1 KB or more (gzip); the API unpacks them, refusing anything over 8 MB unpacked | a compressed batch is stored; a "zip bomb" gets 413 | Done |
| AG-6 | Update in place by running a newer `lectio-agent.exe` | settings and link are kept | Done |
| AG-7 | Tell the API when the PC shuts down, sleeps/hibernates or the agent is stopped | no "went offline" alert follows a normal shutdown | Done (1.3.0) |

### 2.3 Health view

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| HV-1 | Home answers five questions per PC with a coloured dot: too hot? struggling? storage OK? anything broken? safe? | each answer is one plain sentence | Done |
| HV-2 | Advanced details: a tab per component with live values and history charts (24 h, 7 d, 30 d) | charts load from hourly/daily summaries | Done |
| HV-3 | My PCs: list of PCs with online state, shield, readings, fixes, location and switches | removing a PC erases its data | Done |
| HV-4 | Map of PCs by country, or exact position when switched on | see LOC-1 | Done |
| HV-5 | Live Monitor, Analytics, Sensors and Metrics Studio pages for technical users | under "Advanced" in the menu | Done |

### 2.4 Alerts

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| AL-1 | Raise alerts from 55 rules with sourced limits ([alert-thresholds.md](alert-thresholds.md)); a breach must last before it alerts, and clears on its own | a 1-reading spike doesn't alert; recovery closes the alert | Done |
| AL-2 | Show new alerts as a pop-up and on the bell | the pop-up appears within seconds while the site is open | Done |
| AL-3 | Email the owner for warnings and critical alerts, at most once per 30 min per PC and problem; can be switched off | cooldown respected | Done |
| AL-4 | Show critical alerts as a Windows notification on the PC, with "Open dashboard" | arrives within 15 s | Done |
| AL-5 | Every alert has a **Fix** button (pop-up, alerts window, My PCs, Activity) that opens it with ways to solve it | clicking Fix shows the options and starts the explanation | Done |
| AL-6 | Explain the likely cause and steps ("Why is this happening?"), by AI with a rule-based fallback | answer in under 10 s, or the fallback | Done |
| AL-7 | **Went offline without warning:** a PC silent for 5 minutes that didn't say goodbye raises a critical alert and an email; a second email when it's back | goodbye → no alert; silence → one alert, one email | Done |

### 2.5 Fixes

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| FX-1 | Offer fixes from a fixed catalogue for each alert, best first (AI ranks, rules fall back) | only catalogue fixes can be requested | Done |
| FX-2 | Run small fixes from the website; big fixes ask "Allow?" on the PC | "No" on the PC means nothing runs | Done |
| FX-3 | Undo fixes that can be undone; timed fixes undo themselves | undo is offered only where possible | Done |
| FX-4 | The owner chooses in Settings: let Lectio fix, always ask on the PC, or only suggest | "Only suggest" shows steps and never changes a PC | Done |
| FX-5 | **Solve with AI:** the AI writes a short PowerShell script for an alert; the owner reads it (plain steps and the exact script) and clicks Run; the PC shows the exact script and asks (No is the default) | see SEC-6 for the safety rules | Done (1.3.0) |
| FX-6 | AI scripts are off for every PC until the owner switches them on (My PCs) | Run is disabled and says why | Done |

### 2.6 Security (antivirus)

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| AV-1 | Report Microsoft Defender's state every 2 minutes: protection on, definitions age, last scans, threats found | Security tab and the "Is it safe?" answer | Done |
| AV-2 | Alert on active threats, protection off, old definitions or scans, programs disguised as Windows | alert rules SECURITY_* | Done |
| AV-3 | Quick scan, full scan, update definitions and remove threats from the dashboard | via the fix pipeline; Defender acts, Lectio never deletes files | Done |

### 2.7 Activity log

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| LOG-1 | An Activity page lists sign-ins (browser, masked address), alerts opened/closed, fixes, PCs linked/removed, agent updates, daily checks and unexpected shutdowns, grouped by day, with filters | design A | Done |
| LOG-2 | Entries are deleted automatically after 7 days | MongoDB TTL index | Done |
| LOG-3 | Only the owner sees their entries | other accounts get nothing | Done |

### 2.8 Daily check

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| DC-1 | At 8 pm PC time (or the next start), the agent asks for the day's report | once per PC per day | Done (1.3.0) |
| DC-2 | The report has a score out of 100, a verdict, what was found (heat, load, memory, storage, errors, alerts, security, uptime) and a numbered to-do list; AI polishes the wording, rules work without it | design A card on Home | Done |
| DC-3 | A Windows notification links to the report | opens the dashboard on it | Done |
| DC-4 | Reports are kept 30 days; older ones can be picked on the card | TTL index | Done |

### 2.9 Unexpected shutdowns

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| OUT-1 | After a restart, the agent reads Windows' record of an unclean shutdown (Kernel-Power 41): blue screen with stop code, power button held, or power lost / froze, and reports it | reported once, retried until delivered | Done (1.3.0) |
| OUT-2 | Without a Windows record, Lectio infers: readings from the silent time arrived later = lost connection; otherwise switched off | cause set 3 min after it's back | Done |
| OUT-3 | Home shows the story in order: alerts just before, when it stopped, when it came back and why, with "Run a full scan" and "See readings" (design D) | shown for 7 days; kept 30 | Done |

### 2.10 Location

| Id | Requirement | Acceptance | Status |
| --- | --- | --- | --- |
| LOC-1 | Off until the owner switches it on per PC; exact from Windows Location, approximate (city) from the internet address otherwise | only the owner sees it | Done |
| LOC-2 | Switching off deletes the position and its 30-day history | history empty after switching off | Done |

### 2.11 Planned

| Id | Requirement | Status |
| --- | --- | --- |
| P-1 | Watch for new programs set to start with Windows | Planned |
| P-2 | Laptop battery wear and charger state | Planned |
| P-3 | Several people sharing one account's PCs (family/office) | Planned |
| P-4 | Code-signed agent (no SmartScreen warning) | Planned |

## 3. Non-functional requirements

| Id | Area | Requirement |
| --- | --- | --- |
| NF-1 | Latency | a reading on the dashboard < 10 s; critical alert on the PC < 15 s; AI answers 1–5 s (model `gemini-3.1-flash-lite`, fallback `gemini-3-flash-preview`) |
| NF-2 | Availability | 99.5% monthly for the API on a paid plan (the free plan sleeps after 15 min without traffic) |
| NF-3 | Scale | 100 PCs per API process at 5-second readings; more with Redis and more processes |
| NF-4 | Storage | readings in a MongoDB time-series collection (MongoDB 7+), empty fields not stored: about 85% smaller than the classic layout in tests |
| NF-5 | Agent footprint | under 1% CPU and ~40 MB RAM; uploads compressed |
| NF-6 | Security | OWASP ASVS level 1 baseline; rate limits; CSP and security headers; see [security-assessment.md](security-assessment.md) |
| NF-7 | Privacy | data minimisation; location and AI scripts opt-in per PC; retention limits below |
| NF-8 | Accessibility | WCAG 2.1 AA: keyboard use, labels, contrast (high-contrast buttons on Solve with AI) |
| NF-9 | Language | plain English, no jargon in anything a user reads |
| NF-10 | Compatibility | Windows 10 and 11 (agent); current Chrome, Edge, Firefox, Safari, on desktop and phone (website) |

## 4. Data retention

| Data | Kept | How |
| --- | --- | --- |
| Raw readings | 7 days | time-series `expireAfterSeconds` |
| Hourly / daily summaries | 90 days / 2 years | TTL |
| Activity log | 7 days | TTL |
| Daily reports, unexpected-shutdown records, AI scripts, location history | 30 days | TTL |
| Alerts, fix history | while the PC exists | deleted with the PC or account |

## 5. Safety requirements for fixes run on a PC

| Id | Requirement |
| --- | --- |
| SEC-1 | The agent only runs fixes from its own built-in catalogue; it checks every parameter again |
| SEC-2 | Big fixes and every AI script ask on the PC first; no answer within 5 minutes means no |
| SEC-3 | The fix level in Settings is checked when a fix is asked for and again when the agent takes it |
| SEC-4 | Every request and result is in the fix history and the Activity log |
| SEC-5 | Asking for fixes has its own per-user rate limit |
| SEC-6 | AI scripts must pass the same checker on the server and the agent: only listed commands; nothing that downloads, deletes, closes programs, runs hidden or encoded code, or touches antivirus settings, accounts, scheduled tasks or Lectio; at most 30 lines. The agent also checks the script's SHA-256 matches the one shown |
| SEC-7 | Data from the PC sent to the AI is reduced to plain characters and marked as data, not instructions |

## 6. Constraints and assumptions

- Windows 10/11 with Microsoft Defender (or another registered antivirus for the basic state).
- Some sensors (voltages, VRM, drive health) aren't exposed on every PC.
- MVP hosting on free tiers: Render, MongoDB Atlas, Upstash Redis, Vercel; email through SendLiberty with a Gmail sender (~200 a day).
- The agent isn't code-signed yet, so Windows SmartScreen warns on first run.
