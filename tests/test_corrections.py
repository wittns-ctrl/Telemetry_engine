"""The Nov 2026 corrections: removing PCs from either side, PC status, settings
that reach the PC and open pages at once, read alerts, and the zipped log."""

import io
import zipfile
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest

from app.core.security import hash_token
from app.models.alert import AlertSeverity, AnomalyAlertDocument
from app.models.audit_log import AuditEventType, AuditLog
from app.models.log_archive import LogArchive
from app.models.removed_device import RemovedDevice
from app.models.telemetry import Device, TelemetrySnapshot
from app.services import log_archive
from app.services.pc_status import status_of

KEY = "corrections-device-key-0123456789"
AGENT = {"X-Device-Key": KEY}
ANNOUNCE = "app.services.account_events.announce"


@pytest.fixture
async def keyed_device(test_device):
    test_device.ingest_key_hash = hash_token(KEY)
    await test_device.save()
    return test_device


def _types(mock) -> list[str]:
    return [c.args[1]["type"] for c in mock.await_args_list]


# ------------------------------------------------------------------ removing a PC

class TestRemoval:
    async def test_removed_on_the_website_the_agent_is_told(self, async_client, auth_headers, keyed_device):
        with patch(ANNOUNCE, AsyncMock()) as announce:
            r = await async_client.delete(f"/api/v1/devices/{keyed_device.id}", headers=auth_headers)
        assert r.status_code == 204
        assert "device_removed" in _types(announce)
        assert await RemovedDevice.find_one(RemovedDevice.ingest_key_hash == hash_token(KEY))
        r = await async_client.get("/api/v1/agent/fixes/next", headers=AGENT)
        assert r.status_code == 410  # the agent then asks on the PC whether to uninstall

    async def test_an_unknown_key_is_still_401(self, async_client):
        r = await async_client.get("/api/v1/agent/fixes/next", headers={"X-Device-Key": "never-issued-key-0123456789"})
        assert r.status_code == 401

    async def test_agent_uninstalled_removes_the_pc(self, async_client, auth_headers, keyed_device):
        with patch(ANNOUNCE, AsyncMock()) as announce:
            r = await async_client.delete("/api/v1/agent/device", headers=AGENT)
        assert r.status_code == 204
        assert await Device.get(keyed_device.id) is None
        sent = [c.args[1] for c in announce.await_args_list if c.args[1]["type"] == "device_removed"]
        assert sent and sent[0]["by"] == "pc"
        log = await AuditLog.find_one(AuditLog.event_type == AuditEventType.DEVICE_REMOVED)
        assert log.details["by"] == "pc"
        r = await async_client.get("/api/v1/devices", headers=auth_headers)
        assert all(d["id"] != str(keyed_device.id) for d in r.json()["devices"])


# ------------------------------------------------------------------ PC status

class TestStatus:
    def _device(self, **kw):
        return Device.model_construct(**{"last_seen": None, "agent_last_seen": None, "goodbye_at": None,
                                         "goodbye_reason": None, **kw})

    def test_states(self):
        now = datetime.now(timezone.utc)
        assert status_of(self._device(), now)[0] == "never"
        assert status_of(self._device(last_seen=now - timedelta(seconds=10)), now)[0] == "online"
        assert status_of(self._device(last_seen=now - timedelta(minutes=3)), now)[0] == "offline"
        stopped = self._device(last_seen=now - timedelta(seconds=20), goodbye_at=now - timedelta(seconds=15),
                               goodbye_reason="stop")
        assert status_of(stopped, now)[0] == "agent_stopped"  # at once, not after 45 s
        off = self._device(last_seen=now - timedelta(minutes=10), goodbye_at=now - timedelta(minutes=10),
                           goodbye_reason="shutdown")
        assert status_of(off, now)[0] == "pc_off"

    async def test_goodbye_is_pushed_and_check_in_clears_it(self, async_client, keyed_device):
        with patch(ANNOUNCE, AsyncMock()) as announce:
            r = await async_client.post("/api/v1/agent/goodbye", headers=AGENT, json={"reason": "stop"})
            assert r.status_code == 204
            sent = announce.await_args_list[-1].args[1]
            assert sent["type"] == "device_status" and sent["status"] == "agent_stopped"
            await async_client.get("/api/v1/agent/fixes/next", headers=AGENT)
            back = announce.await_args_list[-1].args[1]
            assert back["type"] == "device_status" and back["status"] == "online"
        assert (await Device.get(keyed_device.id)).goodbye_at is None

    async def test_device_list_says_the_status(self, async_client, auth_headers, keyed_device):
        await async_client.post("/api/v1/agent/goodbye", headers=AGENT, json={"reason": "stop"})
        d = (await async_client.get("/api/v1/devices", headers=auth_headers)).json()["devices"][0]
        assert d["status"] == "agent_stopped" and d["status_since"]


# ------------------------------------------------------------------ settings apply at once

class TestInstantSettings:
    async def test_pc_switch_reaches_the_agent_on_its_next_check_in(self, async_client, auth_headers, keyed_device):
        await async_client.get("/api/v1/agent/fixes/next", headers=AGENT)  # warms the device cache
        with patch(ANNOUNCE, AsyncMock()) as announce:
            r = await async_client.patch(f"/api/v1/devices/{keyed_device.id}", headers=auth_headers,
                                         json={"ai_scripts_enabled": True, "location_enabled": True})
        assert r.status_code == 200
        assert "device" in _types(announce)
        got = (await async_client.get("/api/v1/agent/fixes/next", headers=AGENT)).json()["settings"]
        assert got["ai_scripts_enabled"] is True and got["location_enabled"] is True
        assert (await async_client.get("/api/v1/agent/location", headers=AGENT)).json()["wanted"] is True

    async def test_account_settings_apply_on_the_next_request(self, async_client, auth_headers, keyed_device, test_user):
        await async_client.get("/api/v1/auth/me", headers=auth_headers)  # cached copy of the account
        with patch(ANNOUNCE, AsyncMock()) as announce:
            r = await async_client.patch("/api/v1/auth/profile", headers=auth_headers,
                                         json={"email_alerts": False, "fix_level": "suggest"})
        assert r.status_code == 200 and r.json()["email_alerts"] is False
        assert "user" in _types(announce)
        me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
        assert me["email_alerts"] is False and me["fix_level"] == "suggest"
        got = (await async_client.get("/api/v1/agent/fixes/next", headers=AGENT)).json()["settings"]
        assert got["fix_level"] == "suggest"

    async def test_profile_change_keeps_other_fields(self, async_client, auth_headers, test_user):
        await async_client.patch("/api/v1/auth/profile", headers=auth_headers, json={"email_alerts": False})
        await async_client.patch("/api/v1/auth/profile", headers=auth_headers, json={"fix_level": "suggest"})
        me = (await async_client.get("/api/v1/auth/me", headers=auth_headers)).json()
        assert me["email_alerts"] is False and me["fix_level"] == "suggest"


# ------------------------------------------------------------------ read alerts

class TestReadAlerts:
    async def _alerts(self, user, device, n=3):
        out = []
        for i in range(n):
            a = AnomalyAlertDocument(user_id=user.id, device_id=device.id, rule_name=f"RULE_{i}",
                                     severity=AlertSeverity.WARNING, metric_name="m", trigger_value=1,
                                     threshold_limit=0, message="Something: x", is_active=i == 0)
            await a.insert()
            out.append(a)
        return out

    async def test_mark_one_then_all(self, async_client, auth_headers, test_user, test_device):
        alerts = await self._alerts(test_user, test_device)
        count = lambda: async_client.get("/api/v1/alerts/unread-count", headers=auth_headers)  # noqa: E731
        assert (await count()).json()["unread"] == 3
        r = await async_client.post(f"/api/v1/alerts/{alerts[0].id}/read", headers=auth_headers)
        assert r.json()["marked"] == 1
        assert (await count()).json()["unread"] == 2
        with patch(ANNOUNCE, AsyncMock()) as announce:
            r = await async_client.post("/api/v1/alerts/read-all", headers=auth_headers)
        assert r.json()["marked"] == 2 and "alerts_read" in _types(announce)
        assert (await count()).json()["unread"] == 0
        # Reading doesn't close anything.
        listed = (await async_client.get("/api/v1/alerts", headers=auth_headers)).json()["alerts"]
        assert sum(a["is_active"] for a in listed) == 1 and all(a["read_at"] for a in listed)

    async def test_only_your_own(self, async_client, other_auth_headers, test_user, test_device):
        alerts = await self._alerts(test_user, test_device, 1)
        r = await async_client.post(f"/api/v1/alerts/{alerts[0].id}/read", headers=other_auth_headers)
        assert r.json()["marked"] == 0
        r = await async_client.post("/api/v1/alerts/read-all", headers=other_auth_headers)
        assert r.json()["marked"] == 0


# ------------------------------------------------------------------ logs

class TestLogs:
    async def test_filters(self, async_client, auth_headers, test_user, test_device):
        uid = str(test_user.id)
        await AuditLog(user_id=uid, event_type=AuditEventType.DEVICE_LINKED,
                       details={"device_id": str(test_device.id)}).insert()
        await AuditLog(user_id=uid, event_type=AuditEventType.LOGIN_FAILURE, success=False).insert()
        get = lambda **p: async_client.get("/api/v1/activity", headers=auth_headers, params=p)  # noqa: E731
        assert [i["title"] for i in (await get(device_id=str(test_device.id))).json()["items"]] == ["PC connected"]
        assert [i["title"] for i in (await get(tone="warn")).json()["items"]] == ["Failed sign-in attempt"]
        assert [i["title"] for i in (await get(q="sign-in failed")).json()["items"]] == ["Failed sign-in attempt"]

    async def test_a_day_is_zipped_and_downloads_as_csv(self, async_client, auth_headers, test_user):
        uid = str(test_user.id)
        day = datetime.now(timezone.utc) - timedelta(days=6)
        noon = day.replace(hour=12, minute=0, second=0, microsecond=0)
        for i in range(20):
            await AuditLog(user_id=uid, event_type=AuditEventType.LOGIN_SUCCESS, created_at=noon + timedelta(minutes=i),
                           ip_address="10.0.0.1").insert()
        assert await log_archive.archive_day(day) == 1
        assert await log_archive.archive_day(day) == 0  # once only
        archive = await LogArchive.find_one(LogArchive.user_id == uid)
        assert archive.entries == 20 and len(archive.data) < archive.raw_bytes

        listed = (await async_client.get("/api/v1/activity/archives", headers=auth_headers)).json()
        assert listed["archives"][0]["day"] == archive.day and listed["kept_days"] == 90
        r = await async_client.get(f"/api/v1/activity/archives/{archive.day}", headers=auth_headers)
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            text = z.read(f"lectio-log-{archive.day}.csv").decode("utf-8-sig")
        assert text.splitlines()[0].startswith("time_utc,kind,title") and text.count("Signed in") == 20

    async def test_archive_is_private(self, async_client, other_auth_headers, test_user):
        await LogArchive(user_id=str(test_user.id), day="2026-11-01", entries=1, raw_bytes=1, data=b"x").insert()
        r = await async_client.get("/api/v1/activity/archives/2026-11-01", headers=other_auth_headers)
        assert r.status_code == 404


class TestLogDownload:
    async def test_last_7_days_download_follows_the_filters(self, async_client, auth_headers, test_user):
        uid = str(test_user.id)
        await AuditLog(user_id=uid, event_type=AuditEventType.LOGIN_SUCCESS).insert()
        await AuditLog(user_id=uid, event_type=AuditEventType.LOGIN_FAILURE, success=False).insert()
        r = await async_client.get("/api/v1/activity/export", headers=auth_headers, params={"tone": "warn"})
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        assert "lectio-log-last-7-days" in r.headers["content-disposition"]
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            text = z.read(z.namelist()[0]).decode("utf-8-sig")
        assert "Failed sign-in attempt" in text and "Signed in," not in text

    async def test_needs_sign_in(self, async_client):
        assert (await async_client.get("/api/v1/activity/export")).status_code == 401


class TestCatchingUp:
    def _batch(self, waiting, minutes_ago=0, n=1):
        ts = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
        return {"waiting": waiting, "readings": [
            {"event_id": f"evt-catch-{minutes_ago:04d}-{i:03d}", "timestamp": (ts + timedelta(seconds=i)).isoformat(),
             "sensor_id": "agent-1"} for i in range(n)]}

    async def test_backlog_shows_catching_up_then_online(self, async_client, auth_headers, keyed_device):
        with patch(ANNOUNCE, AsyncMock()) as announce:
            r = await async_client.post("/api/v1/telemetry/ingest/batch", headers=AGENT, json=self._batch(1200))
            assert r.status_code == 202
            sent = [c.args[1] for c in announce.await_args_list if c.args[1]["type"] == "device_status"]
            assert sent[-1]["status"] == "catching_up" and sent[-1]["backlog"] == 1200
            d = (await async_client.get("/api/v1/devices", headers=auth_headers)).json()["devices"][0]
            assert d["status"] == "catching_up" and d["backlog"] == 1200

            announce.reset_mock()
            await async_client.post("/api/v1/telemetry/ingest/batch", headers=AGENT, json=self._batch(1100, 30))
            assert not [c for c in announce.await_args_list if c.args[1]["type"] == "device_status"]  # throttled

            await async_client.post("/api/v1/telemetry/ingest/batch", headers=AGENT, json=self._batch(0, 60))
            sent = [c.args[1] for c in announce.await_args_list if c.args[1]["type"] == "device_status"]
            assert sent[-1]["status"] == "online"
        d = (await async_client.get("/api/v1/devices", headers=auth_headers)).json()["devices"][0]
        assert d["status"] == "online" and d["backlog"] == 0

    async def test_old_agents_without_waiting_still_work(self, async_client, keyed_device):
        body = self._batch(0)
        del body["waiting"]
        r = await async_client.post("/api/v1/telemetry/ingest/batch", headers=AGENT, json=body)
        assert r.status_code == 202

    async def test_backlog_readings_are_flagged_for_live_pages(self, keyed_device):
        from app.services.ingest_processor import Job, ingest_processor
        old = TelemetrySnapshot(timestamp=datetime.now(timezone.utc) - timedelta(hours=5), sensor_id="agent-1")
        new = TelemetrySnapshot(timestamp=datetime.now(timezone.utc), sensor_id="agent-1")
        with patch("app.services.ingest_processor.manager.broadcast_to_device", AsyncMock()) as b:
            await ingest_processor.process(Job(str(keyed_device.user_id), str(keyed_device.id), "PC", [old], 0.0))
            await ingest_processor.process(Job(str(keyed_device.user_id), str(keyed_device.id), "PC", [new], 0.0))
        flags = [c.args[2]["backlog"] for c in b.await_args_list if c.args[2].get("type") == "telemetry"]
        assert flags == [True, False]


class TestHome:
    async def test_one_request_has_the_first_screen(self, async_client, auth_headers, test_user, test_device, other_auth_headers):
        from app.models.telemetry import TelemetrySnapshotDocument
        await TelemetrySnapshotDocument(user_id=test_user.id, device_id=test_device.id,
                                        timestamp=datetime.now(timezone.utc), sensor_id="agent-1").insert()
        await AnomalyAlertDocument(user_id=test_user.id, device_id=test_device.id, rule_name="R", severity=AlertSeverity.WARNING,
                                   metric_name="m", trigger_value=1, threshold_limit=0, message="Hot: x").insert()
        body = (await async_client.get("/api/v1/home", headers=auth_headers)).json()
        assert [d["id"] for d in body["devices"]] == [str(test_device.id)]
        assert body["latest"]["device_id"] == str(test_device.id)
        assert len(body["alerts"]) == 1 and body["unread_alerts"] == 1
        other = (await async_client.get("/api/v1/home", headers=other_auth_headers)).json()
        assert other["devices"] == [] and other["latest"] is None and other["unread_alerts"] == 0

    async def test_needs_sign_in(self, async_client):
        assert (await async_client.get("/api/v1/home")).status_code == 401


class TestAgentUpdatedNotice:
    async def test_new_version_is_announced_once(self, async_client, keyed_device):
        with patch(ANNOUNCE, AsyncMock()) as announce:
            await async_client.get("/api/v1/agent/fixes/next", headers=AGENT, params={"agent_version": "1.5.2"})
            await async_client.get("/api/v1/agent/fixes/next", headers=AGENT, params={"agent_version": "1.5.2"})
            await async_client.get("/api/v1/agent/fixes/next", headers=AGENT, params={"agent_version": "1.6.0"})
            await async_client.get("/api/v1/agent/fixes/next", headers=AGENT, params={"agent_version": "1.6.0"})
        sent = [c.args[1] for c in announce.await_args_list if c.args[1]["type"] == "agent_updated"]
        assert len(sent) == 1
        assert sent[0]["version"] == "1.6.0" and sent[0]["previous"] == "1.5.2"
        assert sent[0]["device_name"] == keyed_device.device_name


class TestLateGoodbye:
    async def _silent_pc(self, keyed_device, minutes=20):
        from app.services import offline_watch
        now = datetime.now(timezone.utc)
        last = now - timedelta(minutes=minutes)
        await Device.get_pymongo_collection().update_one(
            {"_id": keyed_device.id}, {"$set": {"last_seen": last, "agent_last_seen": last}})
        with patch("app.services.offline_watch.email_service.send_offline_email", AsyncMock(return_value=False)):
            opened = await offline_watch.notice_silent(now)
        assert len(opened) == 1
        return opened[0], last

    async def test_late_shutdown_note_clears_the_false_alarm(self, async_client, keyed_device):
        from app.models.incident import Incident
        incident, last = await self._silent_pc(keyed_device)
        r = await async_client.post("/api/v1/agent/goodbye", headers=AGENT,
                                    json={"reason": "shutdown", "at": (last + timedelta(seconds=5)).isoformat()})
        assert r.status_code == 204
        alert = await AnomalyAlertDocument.get(incident.alert_id)
        assert alert.is_active is False and alert.resolved_reason == "shutdown_normal" and alert.read_at
        assert await Incident.get(incident.id) is None
        closed = await AuditLog.find_one(AuditLog.event_type == AuditEventType.ALERT_CLOSED)
        assert closed.details["reason"] == "shutdown_normal"

    async def test_a_crash_windows_reported_is_not_cleared(self, async_client, keyed_device):
        from app.models.incident import Incident
        incident, last = await self._silent_pc(keyed_device)
        incident.cause = "bluescreen"
        await incident.save()
        await async_client.post("/api/v1/agent/goodbye", headers=AGENT,
                                json={"reason": "shutdown", "at": (last + timedelta(seconds=5)).isoformat()})
        assert (await AnomalyAlertDocument.get(incident.alert_id)).is_active is True
        assert await Incident.get(incident.id) is not None

    async def test_a_note_for_another_time_changes_nothing(self, async_client, keyed_device):
        incident, last = await self._silent_pc(keyed_device)
        await async_client.post("/api/v1/agent/goodbye", headers=AGENT,
                                json={"reason": "shutdown", "at": (last - timedelta(hours=3)).isoformat()})
        assert (await AnomalyAlertDocument.get(incident.alert_id)).is_active is True

    async def test_an_on_time_goodbye_still_works(self, async_client, keyed_device):
        r = await async_client.post("/api/v1/agent/goodbye", headers=AGENT, json={"reason": "shutdown"})
        assert r.status_code == 204
        assert (await Device.get(keyed_device.id)).goodbye_reason == "shutdown"


class TestShutdownGoodbyeHold:
    async def test_check_ins_right_after_a_shutdown_goodbye_keep_it(self, async_client, keyed_device):
        await async_client.post("/api/v1/agent/goodbye", headers=AGENT, json={"reason": "shutdown"})
        await async_client.get("/api/v1/agent/fixes/next", headers=AGENT)  # one last check-in as Windows closes
        assert (await Device.get(keyed_device.id)).goodbye_at is not None

    async def test_a_pc_that_stays_on_shows_online(self, keyed_device):
        now = datetime.now(timezone.utc)
        d = Device.model_construct(last_seen=now, agent_last_seen=now, goodbye_at=now - timedelta(seconds=50),
                                   goodbye_reason="shutdown", backlog=0)
        assert status_of(d, now)[0] == "online"


class TestAllPrograms:
    def _procs(self, n):
        return [{"name": f"prog{i}.exe", "pid": 1000 + i, "cpu_percent": 0.1, "memory_mb": 10.0} for i in range(n)]

    async def test_full_list_only_while_someone_is_looking(self, async_client, auth_headers, keyed_device):
        # Nobody looking: the agent isn't asked, and a list sent anyway is dropped.
        s = (await async_client.get("/api/v1/agent/fixes/next", headers=AGENT)).json()["settings"]
        assert s["full_processes"] is False
        with patch(ANNOUNCE, AsyncMock()) as announce:
            await async_client.post("/api/v1/agent/processes", headers=AGENT, json={"processes": self._procs(3)})
        assert not [c for c in announce.await_args_list if c.args[1]["type"] == "processes"]

        # The owner opens "Show all programs".
        r = await async_client.post(f"/api/v1/devices/{keyed_device.id}/processes/watch", headers=auth_headers)
        assert r.status_code == 200 and r.json()["latest"] is None
        s = (await async_client.get("/api/v1/agent/fixes/next", headers=AGENT)).json()["settings"]
        assert s["full_processes"] is True
        with patch(ANNOUNCE, AsyncMock()) as announce:
            r = await async_client.post("/api/v1/agent/processes", headers=AGENT, json={"processes": self._procs(250)})
        assert r.status_code == 204
        sent = [c.args[1] for c in announce.await_args_list if c.args[1]["type"] == "processes"]
        assert len(sent) == 1 and len(sent[0]["processes"]) == 250 and sent[0]["device_id"] == str(keyed_device.id)
        # A page opened a moment later gets the last list straight away.
        again = (await async_client.post(f"/api/v1/devices/{keyed_device.id}/processes/watch", headers=auth_headers)).json()
        assert len(again["latest"]["processes"]) == 250

    async def test_only_the_owner_can_ask(self, async_client, other_auth_headers, keyed_device):
        r = await async_client.post(f"/api/v1/devices/{keyed_device.id}/processes/watch", headers=other_auth_headers)
        assert r.status_code in (403, 404)
