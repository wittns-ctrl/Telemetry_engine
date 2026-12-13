# Backup and restore

## What needs protecting

| Data | Where | Can it be rebuilt? |
| --- | --- | --- |
| Accounts, devices, alerts, fixes, audit log | MongoDB Atlas | **No** — must be backed up |
| Hourly/daily summaries | MongoDB Atlas | Partly (raw readings only last 7 days) |
| Raw readings | MongoDB Atlas | No, but they expire after 7 days anyway |
| Location history | MongoDB Atlas | No; expires after 30 days by design |
| Redis contents | Upstash | Yes — caches and counters, rebuilt automatically |
| Code, documents | GitHub | Yes — every clone is a copy |
| Agent releases | GitHub Releases | Yes — rebuild from the tag |
| Secrets | Render env | Re-create from each service (see [secrets-register.md](secrets-register.md)) |

## Current state

The Atlas free tier (M0) has **no automatic backups of its own**, so Lectio
makes its own, **every night at 02:17 UTC**:

1. The GitHub Actions workflow [`backup.yml`](../.github/workflows/backup.yml)
   wakes the API and asks it for a backup (`POST /api/v1/ops/backup`, with
   `BACKUP_TOKEN`).
2. The API reads the database, encrypts the copy with `BACKUP_PASSPHRASE` and
   sends it back ([`app/services/db_backup.py`](../app/services/db_backup.py)).
   Atlas only lets the API's server in, so GitHub couldn't do this itself.
3. GitHub keeps the **encrypted** file for 30 days as a workflow artifact
   (Actions → Database backup → a run → *lectio-db-backup*).

- Every collection is included except the raw readings (`telemetry_snapshots`:
  large, and deleted after 7 days anyway).
- The file is encrypted with AES-256-GCM. The repository is public, so anyone
  signed in to GitHub can download it, but without the passphrase it can't be
  read, or altered undetected. GitHub never has the passphrase.
- A failed night shows as a failed run. GitHub turns scheduled workflows off
  after 60 days without activity in a public repository: look in now and then.

### Set it up (once)

1. Make a token and a passphrase (two different values):
   `python -c "import secrets; print(secrets.token_urlsafe(48))"`
   **Save the passphrase in your password manager**: it's the only way to open
   a backup.
2. Render → the service → Environment: add `BACKUP_TOKEN` and
   `BACKUP_PASSPHRASE`, and let it redeploy.
3. GitHub → the repository → Settings → Secrets and variables → Actions → *New
   repository secret*: `BACKUP_TOKEN`, the same value as on Render.
4. Actions → *Database backup* → *Run workflow* once, and check the run ends
   green with an artifact.

### Back up by hand

From a PC whose address is in Atlas → Network Access (add it as a temporary
entry), with `MONGODB_URI`, `MONGO_DB` and `BACKUP_PASSPHRASE` set:
`python scripts/db_backup.py backup --out <folder outside the repository>`

**Option A — paid Atlas tier (later).** An M10 or larger cluster adds
continuous cloud backups with point-in-time restore. Set:
- snapshot every 6 hours, keep daily snapshots 7 days, weekly 4 weeks, monthly 12 months;
- point-in-time restore window: 2 days.

## Restore

1. **Decide the point in time** to go back to and tell users if data since then
   will be lost.
2. **Restore into a new cluster or database first**, never straight over production:
   - Atlas backups: Backup → snapshot → *Restore* → to a new cluster.
   - Nightly backup: download the artifact, unzip it, then
     `MONGODB_URI="<cluster URI>" BACKUP_PASSPHRASE="<passphrase>" python scripts/db_backup.py restore lectio-backup-YYYY-MM-DD.enc --target-db lectio_restored`
     (it refuses to write into a database that already has data).
3. **Check** the restored data: user count, a known account's devices and alerts.
4. **Switch** Render's `MONGODB_URI` (or `MONGO_DB`) to the restored database;
   Render redeploys and the API migrates indexes on start.
5. **Verify** with the health check and a sign-in.
6. Agents reconnect by themselves; readings they buffered while the API was
   down arrive within minutes.

## Test it

Restore the latest backup into a scratch database **every quarter** and record
the result here:

| Date | Backup used | Restored to | Time taken | Result |
| --- | --- | --- | --- | --- |
| 2026-12-12 | made by hand, 2026-12-12 | temporary local MongoDB 8.2 | 6 s | 1,027 documents, contents identical; the API reads every collection |
| [DATE] | | | | |
