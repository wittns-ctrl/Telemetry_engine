"""scripts/db_backup.py: encrypted backups that restore exactly."""

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

import mongomock
import pytest
from bson import ObjectId
from cryptography.exceptions import InvalidTag

spec = importlib.util.spec_from_file_location("db_backup", Path(__file__).parent.parent / "scripts" / "db_backup.py")
db_backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(db_backup)

PASS = "correct horse battery staple 42"


@pytest.fixture
def client():
    c = mongomock.MongoClient()
    db = c.lectio
    uid = ObjectId()
    db.User.insert_one({"_id": uid, "email": "a@example.com", "created_at": datetime(2026, 11, 1, tzinfo=timezone.utc)})
    db.devices.insert_many([{"user_id": uid, "device_name": f"PC {i}"} for i in range(3)])
    db.telemetry_snapshots.insert_many([{"v": i} for i in range(50)])  # skipped: raw readings
    return c


def test_backup_restores_exactly(client, tmp_path):
    path = db_backup.backup(client.lectio, PASS, str(tmp_path))
    raw = Path(path).read_bytes()
    assert raw.startswith(b"LECTIOBK1") and b"a@example.com" not in raw  # encrypted
    counts = db_backup.restore(client, path, PASS, "restored")
    assert counts == {"User": 1, "devices": 3}
    user = client.restored.User.find_one()
    assert user["email"] == "a@example.com" and isinstance(user["_id"], ObjectId)
    assert user["created_at"].year == 2026  # dates survive as dates
    assert "telemetry_snapshots" not in client.restored.list_collection_names()


def test_wrong_passphrase_cannot_read_it(client, tmp_path):
    path = db_backup.backup(client.lectio, PASS, str(tmp_path))
    with pytest.raises(InvalidTag):
        db_backup.restore(client, path, "wrong passphrase entirely", "restored")


def test_restore_never_overwrites_data_by_accident(client, tmp_path):
    path = db_backup.backup(client.lectio, PASS, str(tmp_path))
    with pytest.raises(SystemExit):
        db_backup.restore(client, path, PASS, "lectio")  # the live database
    assert client.lectio.devices.count_documents({}) == 3


def test_a_changed_file_is_rejected(client, tmp_path):
    path = Path(db_backup.backup(client.lectio, PASS, str(tmp_path)))
    data = bytearray(path.read_bytes())
    data[-5] ^= 0xFF
    path.write_bytes(bytes(data))
    with pytest.raises(InvalidTag):
        db_backup.restore(client, str(path), PASS, "restored")
