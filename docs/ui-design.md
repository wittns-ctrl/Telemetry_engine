# UI design

Every screen below is a real screenshot of the current website (28 November 2026),
taken from a local copy filled with made-up demo data (user "Alex Morgan", PCs
"Office PC", "Lab PC", "Home laptop"). Files are in [images/ui/](images/ui/).

## 1. Design system

| Element | Choice |
| --- | --- |
| Font | **Plus Jakarta Sans** everywhere (website and app) |
| Colours | ink `#0e0e10` (text, black sidebar), ink-600 `#45454c` (secondary text), green `#5cc061` / dark green `#166c2c`–`#2f9e44` (good, main actions), rose `#ec003f` / `#c70036` (problems), amber `#f59e0b` (warnings), light grey page `#eaeaec`, white cards |
| Layout | black sidebar (Home, My PCs, Alerts, Activity, Help, Advanced ▸, Settings), rounded light panel, white cards; on phones the sidebar becomes a menu button |
| Buttons | pill or rounded; main action green or black with white bold text; secondary outlined; high contrast on Solve with AI |
| Status | coloured dots (green / amber / red), chips (*Best*, *You do this*, *Asks on the PC*, *Changes settings*), score rings |
| Language | plain words, questions and answers ("Is it too hot? No. …"), no jargon |
| Icons | Lucide line icons |
| Motion | landing page: scroll-linked card cascade on a damped spring; app: minimal |

## 2. Approved designs

Before each UI change, 3–4 options were shown and the owner picked one.

| Feature | Approved option |
| --- | --- |
| Whole app | black sidebar, green-and-black cards, no glass effects (Nov 16) |
| PC notifications | option D: short plain sentence + *Open dashboard* |
| Security tab | design D, plus a 5th Home question "Is it safe?" and a shield per PC |
| Activity log | design A: one list grouped by day, filter chips, *Fix* on alerts |
| Daily check | design A: score ring, what it found, numbered to-do |
| Went offline | design C: email when it stops and when it's back |
| Unexpected shutdown | design D: incident card with the story in order |
| Solve with AI | design A: inside the alert under the usual fixes, script folded away, high-contrast buttons |

## 3. Screens

### Public

| Screen | File |
| --- | --- |
| Landing, first view | ![](images/ui/01-landing-top.png) `01-landing-top.png` |
| Landing, whole page | `02-landing-full.png` |
| Sign in | `03-sign-in.png` |
| Sign up | `04-sign-up.png` |
| Forgot password | `05-forgot-password.png` |
| Privacy policy / Terms | `06-privacy-policy.png`, `07-terms.png` |

### Signed in

| Screen | What it shows | File |
| --- | --- | --- |
| Home | five questions, *Stopped unexpectedly* card, Daily check card | `10-home-summary.png` |
| Home → Security | Defender state, threats, actions | `11-home-security.png` |
| Home → Processor | live values and history charts | `12-home-processor.png` |
| My PCs | PC list, readings/fixes, location, *Let Lectio AI run scripts* | `13-my-pcs.png` |
| Activity | 7-day log with filters and *Fix* | `14-activity-log.png` |
| Live Monitor / Analytics / Sensors / Metrics Studio | advanced pages | `15`–`18` |
| Settings / Help | | `19-settings.png`, `20-help.png` |
| Alerts window | open alerts with *Fix* | `21-alerts-window.png` |
| Alert with fixes | options, *Fix it* | `22-alert-fix-options.png` |
| Solve with AI | AI steps, the script, *Run*, risk label, why it can't run | `23-solve-with-ai.png` |
| Alert pop-up | new alert while the site is open | `24-alert-popup.png` |

### Phone

`30-phone-landing.png`, `31-phone-sign-in.png`, `32-phone-home.png` (390 × 844).

![Home](images/ui/10-home-summary.png)
![Solve with AI](images/ui/23-solve-with-ai.png)
