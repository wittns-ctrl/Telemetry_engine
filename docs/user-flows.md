# User flows

![The five main user flows](images/user-flows.png)

Screens referred to below are in [images/ui/](images/ui/) and described in [ui-design.md](ui-design.md).

## 1. Get started

1. **Landing page** → *Create free account* (`03-sign-in`, `04-sign-up`). Email + password + the 6-digit code from the email, or *Continue with Google*.
2. **Home** is empty until a PC is linked; *Download for Windows* (also on My PCs → *Add a PC*).
3. On the PC: run `lectio-agent.exe` → Windows asks for permission → *Yes* → sign in with the Lectio account → name the PC → "Done. Lectio now runs in the background."
4. Within a minute the PC appears on **Home** (`10-home-summary`) and **My PCs** (`13-my-pcs`).

Alternative paths: forgot password (`05-forgot-password`) → email link → new password. SmartScreen "Windows protected your PC" → *More info → Run anyway* (agent not code-signed yet).

## 2. An alert, and fixing it

1. A reading stays over a limit long enough → alert.
2. The owner learns about it: **pop-up** while the site is open (`24-alert-popup`), the **bell**, an **email** (warnings and critical), and for critical ones a **Windows notification on the PC** with *Open dashboard*.
3. **Fix** (on the pop-up, in the alerts window `21-alerts-window`, on My PCs or in the Activity log) opens the alert with the ways to solve it, best first (`22-alert-fix-options`), and starts *Why is this happening?*.
4. *Fix it* sends a catalogue fix to the PC. Small fixes run; big ones show *Allow?* on the PC. Things only a person can do show *Show me how* instead.
5. The result appears in the PC's fix history and the Activity log; undoable fixes get *Undo*.
6. The alert closes on its own when the reading is back within its limit, or with *I've dealt with this*.

## 3. Solve with AI

Precondition: My PCs → the PC → *Let Lectio AI run scripts* switched on; account not on "Only suggest".

1. In the alert, below the usual fixes: **Solve with AI** (`23-solve-with-ai`).
2. Lectio AI writes a short PowerShell script from Lectio's own description of the alert.
3. The server checks it (only listed commands). If refused, the AI gets one retry with the reason; if refused again there's no script and a message says to use the fixes above.
4. The owner reads the summary, the numbered steps and, via *Show the script (N lines)*, the exact code, with a label: *Only looks, changes nothing* or *Changes settings*.
5. *Run on {PC}* → the PC shows the exact script with *Yes / No* (No is the default). The agent checks the script again and that its fingerprint matches what was shown.
6. Yes → it runs (5-minute limit) → its output appears in the fix history. No, or no answer in 5 minutes → nothing runs.

If the switch is off, *Run* is disabled with "AI scripts are off for {PC}. Switch them on in My Devices."

## 4. A PC stops without warning

1. The PC goes silent without a goodbye. (Shutdown, sleep, hibernation and stopping the agent all send one, so they're silent by design.)
2. After 5 minutes: critical alert *{PC} went offline without warning* + email "stopped reporting" with what it was doing just before.
3. The PC comes back: the alert closes, a second email "is back online".
4. At start, the agent reads Windows' record: blue screen (stop code), power button held, or power lost / froze. Without one, Lectio infers lost connection (readings from the gap arrived later) or switched off.
5. **Home** shows *{PC} stopped unexpectedly* (`10-home-summary`): what happened just before, when it stopped, when it came back and why, with *Run a full scan* and *See readings*. The Activity log has an entry too.

## 5. The daily check

1. At 8 pm PC time (or the next start if it was off), the agent asks for the day's report.
2. The server builds it from the day's hourly summaries, alerts, fixes and security: a score out of 100, what it found, what to do.
3. A Windows notification "Daily check: 80/100 …" opens the dashboard on the report.
4. **Home** shows the *Daily check* card (`10-home-summary`); earlier days (30) are in its picker.

## 6. Other flows

| Flow | Steps |
| --- | --- |
| Security | Home → *Show advanced details* → **Security** (`11-home-security`): Defender state, threats; *Quick scan*, *Update definitions*, *Remove threat* |
| Location | My PCs → *Show its exact location* on → the map shows the PC; off → position and history deleted |
| Activity | **Activity** (`14-activity-log`): filter All / Sign-ins / Alerts / Fixes / PCs / Security; *Fix* on alert entries; 7 days kept |
| Settings | **Settings** (`19-settings`): profile, password, alert emails, fix level, delete account |
| Remove a PC | My PCs → *Remove*; on the PC: `lectio-agent.exe uninstall --purge` |
| Delete account | Settings → *Delete account* → password → everything erased |
