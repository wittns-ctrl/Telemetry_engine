import React, { useCallback, useEffect, useRef, useState } from "react";
import { Monitor, Plus, RefreshCw, HardDrive, ChartLine, Bell, Download, MapPin, Wrench, Trash2, ShieldAlert, ShieldCheck, ShieldX } from "lucide-react";
import {
  AGENT_DOWNLOAD_URL,
  fetchAgentDownloadInfo,
  deleteDevice,
  fetchDevices,
  fetchLatestTelemetry,
  fetchDeviceAlerts,
  fetchDeviceCountries,
  updateDevice,
  telemetrySocketUrl,
  refreshAccessToken,
  fetchFixHistory,
  cancelFix,
  undoFix,
  peek,
} from "../services/api";
import { onFeed } from "../services/feed";
import { usePcState } from "./pcState";
import { PausedBanner } from "./PausedBanner";
import { PageSkeleton } from "./PageSkeleton";
import { Card, Head, Chip, Ico, Empty, LineGraph, Tabs } from "./ui";
import { ConfirmDialog } from "./ConfirmDialog";
import { FixHistory } from "./fixes";
import { AppsCard } from "./AppsCard";
import { clearDeviceIntent, peekDeviceIntent } from "../services/deviceIntent";
import { alertWords, sortAlerts } from "./alertWords";
import { cx, fmt, timeAgo } from "./format";
import { TITLES, securityLevel, toneOf } from "./security";

// A PC's virus protection at a glance: green shield, or orange/red with the reason.
function SecurityShield({ security }) {
  const level = securityLevel(security);
  if (level === "unknown") return null;
  const tone = toneOf(level);
  const Icon = tone === "bad" ? ShieldX : tone === "warn" ? ShieldAlert : ShieldCheck;
  return (
    <span className={`dev-shield ${tone}`} title={TITLES[level]}>
      <Icon strokeWidth={2} aria-hidden="true" />
      <span className="sr-only">{TITLES[level]}</span>
    </span>
  );
}

const MAX_POINTS = 60;
// Three colours far apart in lightness, so the lines stay distinct. The reading
// tiles above the graph use the same colours: CPU black, GPU grey, Memory green.
const LINES = [
  { key: "ram", name: "Memory", colour: "#1c7a2e" },
  { key: "cpu", name: "Processor", colour: "#0e0e10" },
  { key: "gpu", name: "Graphics", colour: "#8e8e96", tagText: "#0e0e10", tagBg: "#d9d9dc" },
];

const timeLabel = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const pointOf = (snap) => ({
  t: timeLabel(snap.timestamp),
  cpu: snap.cpu?.utilization_percent ?? null,
  ram: snap.ram?.usage_percent ?? null,
  gpu: snap.gpu?.utilization_percent ?? null,
});

/** A device counts as online when it reported within the last two minutes. */
// The server's status wins (agent stopped, shut down...); older servers send none.
const STOPPED = new Set(["agent_stopped", "pc_off", "asleep", "offline"]);
const isOnline = (device) => !STOPPED.has(device.status)
  && Boolean(device.last_seen) && Date.now() - new Date(device.last_seen).getTime() < 120000;

/** How to connect a PC: download the agent and run it. Shown when there are no devices or on "Add a device". */
export function AddDevice({ onRefresh, waiting = false }) {
  // null while checking; false when this server has no agent to hand out yet.
  const [download, setDownload] = useState(null);
  useEffect(() => {
    let cancelled = false;
    fetchAgentDownloadInfo()
      .then((info) => { if (!cancelled) setDownload(info?.available ? info : false); })
      .catch(() => { if (!cancelled) setDownload(false); });
    return () => { cancelled = true; };
  }, []);

  return (
    <Card className="pad col dk">
      <Head icon={Download} title="Connect a PC" />
      <ol className="txt steps">
        <li>On the Windows PC you want to watch, download the Lectio agent{download?.size_mb ? ` (${download.size_mb} MB)` : ""}.</li>
        <li>
          Double-click <b>lectio-agent.exe</b> and choose <b>Yes</b> when Windows asks for permission. If Windows says it
          protected your PC, choose <b>More info</b>, then <b>Run anyway</b>.
        </li>
        <li>Sign in with your Lectio email and password. Your password is only used this once and isn&apos;t saved.</li>
        <li>That&apos;s it: Lectio now runs in the background and starts with Windows. You can close the window.</li>
      </ol>
      <div className="row ac wrap" style={{ gap: "calc(4 * var(--u))" }}>
        {download === false ? (
          <p className="note w" role="status">The Windows agent isn&apos;t available on this server yet. Please try again later.</p>
        ) : (
          <a className="bk lt" href={AGENT_DOWNLOAD_URL}>
            <Download strokeWidth={1.9} aria-hidden="true" /> Download for Windows
          </a>
        )}
        <button type="button" className="bk gr" onClick={onRefresh}>
          <RefreshCw strokeWidth={1.9} aria-hidden="true" /> I&apos;ve started the agent, refresh
        </button>
      </div>
      {waiting && (
        <p className="wait-line" role="status">
          <span className="wait-dot" aria-hidden="true" /> Waiting for your PC. It appears here by itself once the agent is running.
        </p>
      )}
    </Card>
  );
}

// The country names the map can draw, loaded once.
let countriesPromise;
function loadCountries() {
  if (!countriesPromise) {
    countriesPromise = fetchDeviceCountries().catch((err) => {
      countriesPromise = null; // let the next mount try again
      throw err;
    });
  }
  return countriesPromise;
}

/** Where the device is, which places it on the dashboard map. */
function LocationCard({ device, onSaved }) {
  const [countries, setCountries] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [draft, setDraft] = useState(device.country || "");
  const [status, setStatus] = useState({ state: "idle" });

  useEffect(() => {
    let cancelled = false;
    loadCountries()
      .then((list) => !cancelled && setCountries(list))
      .catch((err) => !cancelled && setLoadError(err.message));
    return () => {
      cancelled = true;
    };
  }, []);

  const saved = device.country || "";
  const changed = draft !== saved;
  const saving = status.state === "saving";

  const save = async () => {
    if (!changed || saving) return;
    setStatus({ state: "saving" });
    const country = draft || null;
    try {
      const next = await updateDevice(device.id, { country });
      onSaved(next);
      setStatus({ state: "done", text: country ? `Saved. ${device.device_name} now shows in ${country} on the map.` : "Removed from the map." });
    } catch (err) {
      setStatus({ state: "error", text: err.message });
    }
  };

  return (
    <Card className="pad col dk">
      <Head icon={MapPin} title="Location">
        <span className="sub">Shown on the dashboard map</span>
      </Head>
      {loadError ? (
        <p className="note w" role="alert">Couldn't load the country list. {loadError}</p>
      ) : (
        <form
          className="row ac"
          style={{ gap: "calc(5 * var(--u))" }}
          onSubmit={(e) => {
            e.preventDefault();
            save();
          }}
        >
          <select
            className="inp f1"
            aria-label={`Country ${device.device_name} is in`}
            value={draft}
            disabled={!countries || saving}
            onChange={(e) => {
              setDraft(e.target.value);
              setStatus({ state: "idle" });
            }}
          >
            <option value="">{countries ? "Not on the map" : "Loading countries…"}</option>
            {/* Keep a stored country selectable even before the list arrives. */}
            {!countries && saved && <option value={saved}>{saved}</option>}
            {countries?.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <button type="submit" className="bk lt" disabled={!changed || saving}>
            {saving ? "Saving…" : "Save"}
          </button>
        </form>
      )}
      {status.state === "done" && <p className="note" role="status">{status.text}</p>}
      {status.state === "error" && <p className="note w" role="alert">{status.text}</p>}
      <ExactLocation device={device} onSaved={onSaved} />
      <AiScriptsSwitch device={device} onSaved={onSaved} />
    </Card>
  );
}

/** "Solve with AI" scripts: off until the owner switches them on for this PC. */
function AiScriptsSwitch({ device, onSaved }) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const on = Boolean(device.ai_scripts_enabled);
  const toggle = async () => {
    setSaving(true);
    setError(null);
    // Shown at once; put back if the server says no.
    onSaved({ ...device, ai_scripts_enabled: !on });
    try {
      onSaved(await updateDevice(device.id, { ai_scripts_enabled: !on }));
    } catch (err) {
      onSaved({ ...device, ai_scripts_enabled: on });
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };
  const id = `ai-scripts-${device.id}`;
  const text = on
    ? "On. Solve with AI can send a script Lectio AI wrote to this PC. Every script is shown to you first, checked for safety, and someone at the PC must read it and click Allow. Needs Lectio agent 1.3.0 or later."
    : "Off. When on, Solve with AI on an alert can send a short script Lectio AI wrote to this PC. You read it first, and someone at the PC must allow it.";
  return (
    <>
      <div className="switch-row">
        <span className="f1">
          <b id={`${id}-label`} className="t7">Let Lectio AI run scripts</b>
          <span id={`${id}-desc`} className="sub" style={{ display: "block" }}>{text}</span>
        </span>
        <button type="button" role="switch" aria-checked={on} aria-labelledby={`${id}-label`}
          aria-describedby={`${id}-desc`} className={cx("switch", on && "on")} onClick={toggle} disabled={saving}>
          <i aria-hidden="true" />
        </button>
      </div>
      {error && <p className="note w" role="alert">{error}</p>}
    </>
  );
}

/** Where things stand with the PC's exact position, in plain words. */
function locationText(device) {
  if (!device.location_enabled) {
    return "Off. When on, the PC finds its own position with Windows Location and its pin moves with it. Only you can see it, and its history is kept for 30 days.";
  }
  const loc = device.location;
  if (!loc) return "Waiting for the PC to report it. It needs Lectio agent 1.2.0 or later, running and signed in to Windows.";
  switch (loc.status) {
    case "approximate": {
      const why = { off: "Windows Location is off on the PC", no_user: "nobody is signed in to Windows", unavailable: "Windows couldn't find its position" }[loc.windows_status] || "Windows Location isn't available";
      const area = [loc.city, loc.country].filter(Boolean).join(", ");
      return `Approximate${area ? `: around ${area}` : ""}, from its internet address, because ${why}. It can be far off behind a VPN or a mobile connection. Only you can see it.`;
    }
    case "ok":
      return `Found ${timeAgo(loc.measured_at)}${loc.accuracy_m ? `, accurate to about ${Math.round(loc.accuracy_m)} m` : ""}. Only you can see it.`;
    case "off":
      return "Windows Location is off on this PC. On the PC, open Settings, Privacy & security, Location, and switch on Location services and \"Let desktop apps access your location\".";
    case "no_user":
      return "Waiting for someone to sign in to Windows on this PC.";
    default:
      return "Windows couldn't find this PC's position. Having Wi-Fi switched on helps; PCs on a cable only often can't be located.";
  }
}

export function ExactLocation({ device, onSaved }) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);
  const on = Boolean(device.location_enabled);
  const toggle = async () => {
    setSaving(true);
    setError(null);
    onSaved({ ...device, location_enabled: !on }); // shown at once; put back on failure
    try {
      onSaved(await updateDevice(device.id, { location_enabled: !on }));
    } catch (err) {
      onSaved({ ...device, location_enabled: on });
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };
  const id = `exact-location-${device.id}`;
  return (
    <>
      <div className="switch-row">
        <span className="f1">
          <b id={`${id}-label`} className="t7">Show its exact location</b>
          <span id={`${id}-desc`} className="sub" style={{ display: "block" }}>{locationText(device)}</span>
        </span>
        <button
          type="button"
          role="switch"
          aria-checked={on}
          aria-labelledby={`${id}-label`}
          aria-describedby={`${id}-desc`}
          className={cx("switch", on && "on")}
          onClick={toggle}
          disabled={saving}
        >
          <i aria-hidden="true" />
        </button>
      </div>
      {error && <p className="note w" role="alert">{error}</p>}
    </>
  );
}

/**
 * The user's registered machines: the list on the left, the selected one's
 * live readings on the right. Telemetry is pushed by the host agent
 * (agent/telemetry_agent.py) and streamed here over WebSocket.
 */
export function DevicesView({ onOpenAlerts, onOpenAlert }) {
  // Opens with what was loaded last time (any page), then refreshes.
  const [devices, setDevices] = useState(() => peek("devices")?.devices || []);
  const [loadingDevices, setLoadingDevices] = useState(() => !peek("devices"));
  const [error, setError] = useState(null);
  // "See all apps" on Home opens a given PC at its Storage tab.
  const [selectedId, setSelectedId] = useState(() => peekDeviceIntent()?.id || peek("devices")?.devices?.[0]?.id || null);
  const [showAdd, setShowAdd] = useState(false);

  const [snapshot, setSnapshot] = useState(() => (selectedId ? peek(`latest:${selectedId}`) || null : null));
  const [history, setHistory] = useState([]);
  const [alerts, setAlerts] = useState(() => (selectedId ? peek(`alerts:${selectedId}:true`)?.alerts || [] : []));
  const [socketState, setSocketState] = useState("idle");
  const selectedIdRef = useRef(null);

  // Fixes: this PC's history (the Fixes tab), and the fix being undone or
  // cancelled. Alerts themselves are handled in the alerts window.
  const [view, setView] = useState(() => peekDeviceIntent()?.view || "readings");
  useEffect(() => clearDeviceIntent(), []);
  const [fixes, setFixes] = useState([]);
  const [fixesLoading, setFixesLoading] = useState(false);
  const [fixesError, setFixesError] = useState(null);
  const [busyFixId, setBusyFixId] = useState(null);
  const [fixActionError, setFixActionError] = useState(null);

  // Removing a device (asked first in a dialog).
  const [confirmRemove, setConfirmRemove] = useState(false);

  // Refresh: reloads the list and everything about the selected PC, and
  // reconnects its live feed.
  const [reloadKey, setReloadKey] = useState(0);
  const [refreshing, setRefreshing] = useState(false);
  const [refreshedAt, setRefreshedAt] = useState(null);

  const wsRef = useRef(null);
  const reconnectRef = useRef(null);
  const attemptsRef = useRef(0);

  const loadDevices = useCallback(async () => {
    setLoadingDevices(true);
    setError(null);
    try {
      const list = (await fetchDevices())?.devices || [];
      setDevices(list);
      setSelectedId((current) => (current && list.some((d) => d.id === current) ? current : list[0]?.id || null));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingDevices(false);
    }
  }, []);

  useEffect(() => {
    loadDevices();
  }, [loadDevices]);

  const refreshAll = useCallback(async () => {
    setRefreshing(true);
    attemptsRef.current = 0;
    await loadDevices();
    setReloadKey((k) => k + 1);
    setRefreshedAt(Date.now());
    setRefreshing(false);
  }, [loadDevices]);

  // Changes pushed by the server: a PC's settings (from any open page), its
  // status (agent stopped, back online) and PCs removed elsewhere.
  useEffect(() => onFeed((msg) => {
    if (msg.type === "device" && msg.device) {
      setDevices((list) => list.map((d) => (d.id === msg.device.id ? { ...d, ...msg.device } : d)));
    } else if (msg.type === "device_status") {
      setDevices((list) => list.map((d) => (d.id === msg.device_id ? { ...d, status: msg.status, status_since: msg.since } : d)));
    } else if (msg.type === "device_removed") {
      setDevices((list) => {
        const rest = list.filter((d) => d.id !== msg.device_id);
        setSelectedId((current) => (current === msg.device_id ? rest[0]?.id || null : current));
        return rest;
      });
    }
  }), []);

  // Add or replace one fix (from the API or the live socket), newest first.
  const upsertFix = useCallback((fix) => {
    if (!fix || fix.device_id !== selectedIdRef.current) return;
    setFixes((prev) =>
      [fix, ...prev.filter((f) => f.id !== fix.id)].sort((a, b) => new Date(b.created_at) - new Date(a.created_at)),
    );
  }, []);

  const loadFixes = useCallback(async (deviceId) => {
    setFixesLoading(true);
    try {
      const list = await fetchFixHistory(deviceId);
      if (selectedIdRef.current === deviceId) {
        setFixes(list);
        setFixesError(null);
      }
    } catch (err) {
      if (selectedIdRef.current === deviceId) setFixesError(err.message);
    } finally {
      setFixesLoading(false);
    }
  }, []);

  const pushPoint = useCallback((snap) => {
    if (!snap) return;
    setHistory((prev) => [...prev.slice(-(MAX_POINTS - 1)), pointOf(snap)]);
  }, []);

  // Load the last stored snapshot and active alerts whenever the device changes.
  useEffect(() => {
    if (!selectedId) return undefined;
    let cancelled = false;
    if (selectedIdRef.current !== selectedId) {
      // Another PC: show what was remembered for it (or nothing) until the
      // new data arrives. A refresh keeps what's shown.
      setSnapshot(peek(`latest:${selectedId}`) || null);
      setHistory([]);
      setAlerts(peek(`alerts:${selectedId}:true`)?.alerts || []);
      setFixes(peek(`fixes:${selectedId}`) || []);
    }
    setFixesError(null);
    setFixActionError(null);
    selectedIdRef.current = selectedId;
    loadFixes(selectedId);

    fetchLatestTelemetry(selectedId)
      .then((snap) => {
        if (cancelled) return;
        setSnapshot(snap);
        pushPoint(snap);
      })
      .catch(() => {
        /* 404 until the agent sends its first snapshot */
      });

    fetchDeviceAlerts(selectedId, { activeOnly: true })
      .then((data) => {
        if (!cancelled) setAlerts(data?.alerts || []);
      })
      .catch(() => {});

    return () => {
      cancelled = true;
    };
  }, [selectedId, pushPoint, loadFixes, reloadKey]);

  // Live socket for the selected device.
  useEffect(() => {
    if (!selectedId) return undefined;
    let disposed = false;

    const connect = async () => {
      if (disposed) return;
      setSocketState("connecting");
      const url = await telemetrySocketUrl(selectedId);
      if (disposed) return;
      const ws = new WebSocket(url);
      wsRef.current = ws;

      ws.onopen = () => {
        attemptsRef.current = 0;
        setSocketState("live");
      };

      ws.onmessage = (event) => {
        let data;
        try {
          data = JSON.parse(event.data);
        } catch {
          return;
        }
        if (data.type === "fix" && data.fix) {
          upsertFix(data.fix);
          return;
        }
        // Old readings the PC is catching up on don't replace the live ones.
        if (data.type === "telemetry" && data.telemetry && !data.backlog) {
          setSnapshot(data.telemetry);
          pushPoint(data.telemetry);
        }
        if (Array.isArray(data.alerts) && data.alerts.length) {
          setAlerts((prev) => {
            // The socket sends new, updated and just-closed alerts alike.
            const incoming = new Map(data.alerts.map((a) => [a.id, a]));
            const kept = prev.map((a) => (incoming.has(a.id) ? { ...a, ...incoming.get(a.id) } : a));
            const added = data.alerts.filter((a) => !prev.some((p) => p.id === a.id));
            return [...added, ...kept].filter((a) => a.is_active !== false).slice(0, 50);
          });
        }
      };

      ws.onclose = async (event) => {
        if (disposed) return;
        setSocketState("offline");
        // 1008 = policy violation: usually an expired access token.
        if (event.code === 1008) {
          await refreshAccessToken();
        }
        const delay = Math.min(30000, 1000 * 2 ** attemptsRef.current);
        attemptsRef.current += 1;
        reconnectRef.current = setTimeout(connect, delay);
      };
    };

    connect();

    return () => {
      disposed = true;
      clearTimeout(reconnectRef.current);
      if (wsRef.current) wsRef.current.close();
    };
  }, [selectedId, pushPoint, upsertFix, reloadKey]);

  // While a fix is on its way, check every few seconds in case a live update is missed.
  const pendingFix = fixes.some((f) => f.status === "queued" || f.status === "running");
  useEffect(() => {
    if (!pendingFix || !selectedId) return undefined;
    const timer = setInterval(() => loadFixes(selectedId), 5000);
    return () => clearInterval(timer);
  }, [pendingFix, selectedId, loadFixes]);

  const fixAction = async (fix, action) => {
    setBusyFixId(fix.id);
    setFixActionError(null);
    try {
      upsertFix(action === "undo" ? await undoFix(fix.id) : await cancelFix(fix.id));
    } catch (err) {
      setFixActionError(err.message);
    } finally {
      setBusyFixId(null);
    }
  };
  const undo = (fix) => fixAction(fix, "undo");
  const cancel = (fix) => fixAction(fix, "cancel");

  // Runs from the dialog; a failure shows there and the PC stays.
  const removeSelected = async () => {
    await deleteDevice(selectedId);
    const rest = devices.filter((d) => d.id !== selectedId);
    setConfirmRemove(false);
    setSnapshot(null);
    setHistory([]);
    setAlerts([]);
    setDevices(rest);
    setSelectedId(rest[0]?.id || null);
  };

  const selected = devices.find((d) => d.id === selectedId);
  // Agent stopped, PC off or silent (option A): banner, grey "Paused" readings.
  const pc = usePcState(selected, snapshot?.timestamp || selected?.last_seen);

  if (loadingDevices && !devices.length) {
    return <PageSkeleton variant="devices" text="Getting your PCs…" />;
  }

  if (error) {
    return (
      <div className="page">
        <Card className="pad col">
          <p className="note w" role="alert">{error}</p>
          <div><button type="button" className="bk" onClick={loadDevices}>Try again</button></div>
        </Card>
      </div>
    );
  }

  if (!devices.length) {
    return <div className="page"><AddDevice onRefresh={loadDevices} /></div>;
  }

  const cpu = snapshot?.cpu || {};
  const gpu = snapshot?.gpu || {};
  const ram = snapshot?.ram || {};
  const power = snapshot?.power_vrm || {};
  const storage = snapshot?.storage || [];
  const live = socketState === "live";

  return (
    <div className="page">
      <div className="row stack-sm" style={{ flex: 1 }}>
        <div className="col dev-list">
          {devices.map((d) => {
            const on = d.id === selectedId;
            const online = on ? !pc.paused && (live || isOnline(d)) : isOnline(d);
            return (
              <button key={d.id} type="button" className={cx("dev", on && "on")} aria-pressed={on} onClick={() => setSelectedId(d.id)}>
                <span className="row ac" style={{ gap: "calc(6 * var(--u))" }}>
                  <Ico icon={Monitor} tone={on ? "d" : undefined} />
                  <span className="f1">
                    <b className="t7 cut">{d.device_name}</b>
                    <span className="sub cut" style={{ display: "block" }}>{d.os_info || "Unknown system"}</span>
                  </span>
                </span>
                <span className="row ac" style={{ marginTop: "calc(8 * var(--u))" }}>
                  <Chip tone={online ? undefined : "n"}>{online ? "Online" : "Offline"}</Chip>
                  <SecurityShield security={(on && snapshot?.security) || d.security} />
                  <span className="sub r">{timeAgo(on && snapshot ? snapshot.timestamp : d.last_seen)}</span>
                </span>
              </button>
            );
          })}
          <button type="button" className="dash" aria-expanded={showAdd} onClick={() => setShowAdd((v) => !v)}>
            <Plus strokeWidth={2} aria-hidden="true" />
            Add a PC
          </button>
        </div>

        <div className="col f1">
          {selected && (
            <div className="row ac wrap">
              <b className="t9">{selected.device_name}</b>
              {pc.paused
                ? <span className="chip paused">{pc.catchingUp ? "Catching up" : "Offline"}</span>
                : <Chip tone={live ? undefined : "n"}>{live ? "Live" : socketState === "connecting" ? "Connecting…" : "Offline"}</Chip>}
              <span className="sub">
                {selected.os_info ? `${selected.os_info} · ` : ""}
                {live && snapshot && !pc.paused ? "reporting now" : `last seen ${timeAgo(snapshot?.timestamp || selected.last_seen)}`}
              </span>
              <span className="row ac r" style={{ gap: "calc(3 * var(--u))" }}>
                {refreshedAt && !refreshing && <span className="sub" role="status">Updated {timeAgo(new Date(refreshedAt).toISOString())}</span>}
                <button type="button" className="vd ic" onClick={refreshAll} disabled={refreshing} aria-busy={refreshing}>
                  <RefreshCw strokeWidth={1.9} aria-hidden="true" className={cx(refreshing && "spin")} />
                  {refreshing ? "Refreshing…" : "Refresh"}
                </button>
                <button type="button" className="vd" onClick={() => setConfirmRemove(true)}>
                  Remove
                </button>
              </span>
            </div>
          )}

          {selected && (
            <ConfirmDialog
              open={confirmRemove}
              tone="danger"
              icon={Trash2}
              title={`Remove ${selected.device_name}?`}
              confirmLabel="Remove PC"
              busyLabel="Removing…"
              onConfirm={removeSelected}
              onCancel={() => setConfirmRemove(false)}
            >
              <p>This can&apos;t be undone. Lectio deletes:</p>
              <ul className="cf-list">
                <li>All of this PC&apos;s readings</li>
                <li>Its alerts and fix history</li>
              </ul>
              <p>
                The next time {selected.device_name} is on, it asks whoever is using it whether to uninstall the
                Lectio agent. To add the PC again later, run the agent on it and sign in.
              </p>
            </ConfirmDialog>
          )}

          {selected && (
            <Tabs
              label="Device view"
              value={view}
              onChange={setView}
              items={[
                { id: "readings", label: "Readings", icon: ChartLine },
                { id: "storage", label: "Storage", icon: HardDrive },
                { id: "fixes", label: "Fixes", icon: Wrench, count: fixes.length || undefined },
              ]}
            />
          )}
          {fixActionError && <p className="note w" role="alert">{fixActionError}</p>}

          {showAdd && <AddDevice onRefresh={loadDevices} />}

          {view === "storage" && selected ? (
            <AppsCard device={selected} paused={pc.paused} />
          ) : view === "fixes" && selected ? (
            <FixHistory
              fixes={fixes}
              pc={selected.device_name}
              onUndo={undo}
              onCancel={cancel}
              busyId={busyFixId}
              loading={fixesLoading}
              error={fixesError}
            />
          ) : (
          <>
          <PausedBanner state={pc} />
          {!snapshot ? (
            <Card className="pad col">
              <Empty title="No readings yet">
                <span>Start the Lectio agent on this PC and its readings appear here within a minute.</span>
              </Empty>
            </Card>
          ) : (
            <div className={cx("col", pc.paused && "paused-zone")} style={{ gap: "inherit", flex: 1 }}>
              <div className="g4" style={{ gap: "calc(6 * var(--u))" }}>
                <div className="card mini dk"><span>Processor busy</span><b>{fmt(cpu.utilization_percent, 0, "%")}</b><small>{fmt(cpu.package_temperature_c ?? cpu.core_temperature_c, 0, "°C")} · {fmt(cpu.clock_speed_ghz, 2, " GHz")}</small></div>
                <div className="card mini gy"><span>Graphics busy</span><b>{fmt(gpu.utilization_percent, 0, "%")}</b><small className="cut">{fmt(gpu.core_temperature_c, 0, "°C")}{gpu.gpu_name ? ` · ${gpu.gpu_name}` : ""}</small></div>
                <div className="card mini gd"><span>Memory in use</span><b>{fmt(ram.usage_percent, 0, "%")}</b><small>{fmt(ram.used_gb, 1)} / {fmt(ram.total_gb, 1, " GB")}</small></div>
                <div className="card mini"><span>Power supply</span><b>{fmt(power.psu_12v_voltage, 2, " V")}</b><small>Should stay near 12 V</small></div>
              </div>

              <Card className="chart" style={{ flex: 1, minHeight: "calc(104 * var(--u))" }}>
                <Head icon={ChartLine} title="Live readings">
                  <span className="sub">Last {history.length} readings</span>
                  {live && !pc.paused && <Chip>Live</Chip>}
                </Head>
                <div className="ch-bar">
                  <div className="tabs" aria-hidden="true">
                    {LINES.map((l) => <span key={l.key}><i className="swatch" style={{ background: l.colour }} />{l.name} %</span>)}
                  </div>
                </div>
                <LineGraph
                  endTags
                  series={LINES.map((l) => ({ name: l.name, colour: l.colour, tagText: l.tagText, tagBg: l.tagBg, values: history.map((p) => p[l.key]) }))}
                  labels={history.map((p) => p.t)}
                  unit="%"
                  summary={`CPU, GPU and RAM use over the last ${history.length} readings`}
                />
              </Card>
            </div>
          )}

          {selected && (
            <LocationCard
              key={selected.id}
              device={selected}
              onSaved={(next) => setDevices((list) => list.map((d) => (d.id === next.id ? { ...d, ...next } : d)))}
            />
          )}

          <div className="row stack-sm">
            {storage.length > 0 && (
              <Card className="pad col f1">
                <Head icon={HardDrive} title="Storage" />
                {storage.map((drive, i) => {
                  const total = drive.total_capacity_gb;
                  const free = drive.available_capacity_gb;
                  const usedPct = total ? Math.round(((total - (free ?? 0)) / total) * 100) : null;
                  return (
                    <div key={`${drive.device_name}-${i}`}>
                      <div className="row ac" style={{ marginBottom: "calc(3 * var(--u))" }}>
                        <span className="cut f1" style={{ fontWeight: 500 }}>{drive.device_name || `Drive ${i + 1}`}</span>
                        {usedPct !== null && <span className="sub">{usedPct}% used</span>}
                      </div>
                      {usedPct !== null && (
                        <div className={cx("bar", usedPct >= 90 && "w")} aria-hidden="true"><i style={{ width: `${usedPct}%` }} /></div>
                      )}
                      <span className="sub" style={{ display: "block", marginTop: "calc(2.5 * var(--u))" }}>
                        {fmt(free, 0)} GB free of {fmt(total, 0, " GB")}
                        {drive.smart_health_percent != null ? ` · health ${drive.smart_health_percent}%` : ""}
                      </span>
                    </div>
                  );
                })}
              </Card>
            )}

            <Card className="pad col" style={{ flex: 1.5, minWidth: 0, gap: "calc(5 * var(--u))" }}>
              <Head icon={Bell} title="Alerts">
                {alerts.length > 0 && <Chip tone="w">{alerts.length} open</Chip>}
              </Head>
              {alerts.length === 0 ? (
                <p className="txt">Nothing on {selected?.device_name || "this PC"} needs a look right now.</p>
              ) : (
                <>
                  <ul className="am-list">
                    {sortAlerts(alerts).slice(0, 3).map((a) => {
                      const words = alertWords(a, selected?.device_name);
                      return (
                        <li key={a.id} className="am-row">
                          <span className={cx("am-dot", a.severity === "INFO" && "info")} aria-hidden="true" />
                          <div className="am-text">
                            <b>{words.title}</b>
                            <span className="sub">{words.detail} · {timeAgo(a.created_at)}</span>
                          </div>
                          <button type="button" className="bk am-fix" onClick={() => onOpenAlert?.(a.id)}>
                            <Wrench strokeWidth={2} aria-hidden="true" /> Fix
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                  {alerts.length > 3 && <p className="sub">and {alerts.length - 3} more</p>}
                  <button type="button" className="bk" style={{ alignSelf: "flex-start" }} onClick={() => onOpenAlerts?.()}>
                    <Wrench strokeWidth={1.9} aria-hidden="true" /> See and fix
                  </button>
                </>
              )}
            </Card>
          </div>
          </>
          )}
        </div>
      </div>
    </div>
  );
}
