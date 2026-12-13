"""POST /ops/backup: GitHub's nightly job gets an encrypted copy, nobody else gets anything."""

import asyncio
from datetime import datetime, timezone

import pytest
from bson import ObjectId
from cryptography.exceptions import InvalidTag

from app.api.v1 import backup
from app.core.config import settings
from app.core.rate_limit import AUTH_PATHS
from app.models.user import User
from app.services import db_backup

URL = "/api/v1/ops/backup"
TOKEN = "t" * 20 + "0123456789-backup-token"
PASS = "correct horse battery staple 42"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(settings, "BACKUP_TOKEN", TOKEN)
    monkeypatch.setattr(settings, "BACKUP_PASSPHRASE", PASS)


async def test_the_backup_holds_the_database(async_client, mock_mongo_client, configured):
    db = User.get_pymongo_collection().database
    uid = ObjectId()
    created = datetime(2026, 11, 1, tzinfo=timezone.utc)
    # U+2028 is a line break to some readers, and the file is one document per line.
    await db["User"].insert_one({"_id": uid, "email": "a@example.com", "name": "A é\nB", "created_at": created})
    await db["telemetry_snapshots"].insert_one({"v": 1})

    r = await async_client.post(URL, headers={"X-Backup-Token": TOKEN})

    assert r.status_code == 200
    assert r.content.startswith(b"LECTIOBK1") and b"a@example.com" not in r.content
    assert r.headers["cache-control"] == "no-store"
    assert "lectio-backup-" in r.headers["content-disposition"]
    data = db_backup.unpack(db_backup.decrypt(r.content, PASS))
    assert "telemetry_snapshots" not in data  # raw readings are left out
    user = next(u for u in data["User"] if u["_id"] == uid)
    assert user["name"] == "A é\nB"
    assert user["created_at"] == created.replace(tzinfo=None)  # UTC without the label, as MongoDB stores it
    with pytest.raises(InvalidTag):
        db_backup.decrypt(r.content, "wrong passphrase entirely")


@pytest.mark.parametrize("headers", [{}, {"X-Backup-Token": ""}, {"X-Backup-Token": TOKEN[:-1]}, {"X-Backup-Token": b"caf\xe9"}])
async def test_the_wrong_token_gets_nothing(async_client, mock_mongo_client, configured, headers):
    r = await async_client.post(URL, headers=headers)
    assert r.status_code == 403 and b"LECTIOBK1" not in r.content


async def test_a_signed_in_user_gets_nothing(async_client, auth_headers, configured):
    assert (await async_client.post(URL, headers=auth_headers)).status_code == 403


@pytest.mark.parametrize("token, passphrase", [
    (None, None), ("", ""), (TOKEN, None), (None, PASS), ("short", PASS), (TOKEN, "short"), (" " * 40, PASS),
])
async def test_off_unless_both_settings_are_strong(async_client, mock_mongo_client, monkeypatch, token, passphrase):
    monkeypatch.setattr(settings, "BACKUP_TOKEN", token)
    monkeypatch.setattr(settings, "BACKUP_PASSPHRASE", passphrase)
    r = await async_client.post(URL, headers={"X-Backup-Token": (token or "").strip()})
    assert r.status_code == 503


async def test_one_at_a_time_and_free_again_after_a_failure(async_client, mock_mongo_client, configured, monkeypatch):
    waiting, go = asyncio.Event(), asyncio.Event()

    async def slow(db, passphrase):
        waiting.set()
        await go.wait()
        raise RuntimeError("database went away")

    real = db_backup.create
    monkeypatch.setattr(backup.db_backup, "create", slow)
    first = asyncio.create_task(async_client.post(URL, headers={"X-Backup-Token": TOKEN}))
    await waiting.wait()
    assert (await async_client.post(URL, headers={"X-Backup-Token": TOKEN})).status_code == 409
    go.set()
    with pytest.raises(RuntimeError):
        await first
    monkeypatch.setattr(backup.db_backup, "create", real)
    assert (await async_client.post(URL, headers={"X-Backup-Token": TOKEN})).status_code == 200


def test_guessing_the_token_is_limited_like_passwords():
    assert URL in AUTH_PATHS


def test_the_endpoint_is_not_in_the_public_schema():
    from app.main import app
    assert URL not in app.openapi()["paths"]
