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
makes its own: **every night at 02:17 UTC** the GitHub Actions workflow
[`backup.yml`](../.github/workflows/backup.yml) runs
[`scripts/db_backup.py`](../scripts/db_backup.py) and keeps an **encrypted**
copy for 30 days as a workflow artifact (Actions → Database backup → a run →
*lectio-db-backup*).

- Every collection is included except the raw readings (`telemetry_snapshots`:
  large, and deleted after 7 days anyway).
- The file is encrypted with AES-256-GCM using `BACKUP_PASSPHRASE`. The
  repository is public: without the passphrase the artifact can't be read or
  altered undetected.

### Set it up (once)

1. GitHub → the repository → Settings → Secrets and variables → Actions →
   *New repository secret*, three times:
   - `MONGODB_URI`: the Atlas connection string (the same as on Render);
   - `MONGO_DB`: the database name (the same as on Render);
   - `BACKUP_PASSPHRASE`: a long passphrase (at least 16 characters).
     **Also save it in your password manager**: it's the only way to open a
     backup, and GitHub never shows a secret again.
2. Atlas → Network Access must allow GitHub's runners (`0.0.0.0/0`, which a
   free Render service needs too).
3. Actions → *Database backup* → *Run workflow* once, and check the run ends
   green with an artifact.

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
| [DATE] | | | | |
