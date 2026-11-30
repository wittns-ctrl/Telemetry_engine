# Releasing the Windows agent

The website's "Download for Windows" buttons point at GitHub's latest-release
link, `https://github.com/wittns-ctrl/Telemetry_engine/releases/latest/download/lectio-agent.exe`,
so a release is live the moment it's published as **Latest**.

## 1. Before building

- Merge the agent's changes to `main`, and deploy the API first if the agent
  uses new endpoints (agents call the API; the API must already understand them).
- Choose the version: `MAJOR.MINOR.PATCH`. New features raise MINOR (1.2.0),
  fixes raise PATCH (1.2.1).
- Add the release to [CHANGELOG.md](../CHANGELOG.md).

## 2. Build (on Windows)

```powershell
cd agent-go
.\build.ps1 -Api https://telemetry-engine-w57g.onrender.com -Version 1.2.0
```

The script runs every agent test first and refuses to build if one fails.
It also **signs** the build with Lectio's private release key
(`%USERPROFILE%\.lectio\agent-signing.key`), writing
`agent-go\dist\lectio-agent.exe.sig`. Installed agents (1.6.0 and later)
check GitHub's latest release every 6 hours and install it by themselves only
if that `.sig` was made with this key for exactly that version and file. It
bakes in the API address and the website address that notifications open
(`-Site`, default `https://getlectio.vercel.app`), then writes
`agent-go\dist\lectio-agent.exe`.

Check it:

```powershell
.\dist\lectio-agent.exe --version
(Get-FileHash .\dist\lectio-agent.exe -Algorithm SHA256).Hash.ToLower()
```

## 3. Test on a PC

1. Run the new `.exe` on a PC that has the previous version installed. It must
   update in place (no "Access is denied") and keep the PC linked.
2. `lectio-agent status` shows uploads succeeding and the right API address.
3. On the dashboard: readings arrive, the Security tab fills in, and — if you
   switched location on — the pin appears.
4. Optional: trigger a test notification with a critical alert.

## 4. Publish

1. https://github.com/wittns-ctrl/Telemetry_engine/releases/new
2. **Tag:** `agent-v1.2.0` → *Create new tag on publish*. Target `main`.
3. **Title:** `Lectio agent 1.2.0`.
4. **Notes:** what's new (from the changelog) and `SHA-256: <hash>`.
5. **Attach** both `lectio-agent.exe` and `lectio-agent.exe.sig` from
   `agent-go\dist` — the names must stay exactly as they are. Without the
   `.sig`, installed agents don't update to this release.
6. **Label:** *Latest* (never *Pre-release*: the download link skips those).
7. *Publish release* (not *Save draft*).

## 5. Check

```powershell
curl -sI https://github.com/wittns-ctrl/Telemetry_engine/releases/latest/download/lectio-agent.exe
```

The `location:` header must point at the new tag.

## Fixing a mistake

- **Wrong file:** edit the release, delete the asset, upload the right one
  (same name), update the SHA-256.
- **Bad release:** mark the previous release as *Latest*; the download link
  follows at once. Installed agents keep their version until someone runs a
  newer `.exe` (agents 1.6.0+ only update to newer versions, never back).

## The release signing key

`%USERPROFILE%\.lectio\agent-signing.key` is the private half of the key
built into every agent (`agent-go/internal/update/key.go`).

- **Back it up** somewhere safe and offline (a USB stick, a password manager).
  If it's lost, installed agents can't be updated automatically any more:
  everyone would have to install a new agent by hand.
- **Never share or commit it.** Anyone who has it can make every PC running
  Lectio install a program of their choosing.
- New key pair (only if it's lost or leaked): `go run ./cmd/lectio-sign
  -genkey <file>`, put the public key in `key.go`, release, and ask everyone
  to install that release by hand once.

## Code signing (recommended)

Unsigned, the agent triggers Windows SmartScreen ("Windows protected your PC").
Signing needs a code-signing certificate (OV, or EV to build reputation at
once). With one, sign after building:

```powershell
signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a .\dist\lectio-agent.exe
```
