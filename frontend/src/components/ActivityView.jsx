import React, { useEffect, useState } from "react";
import { CalendarCheck, Download, Flame, LogIn, Monitor, ShieldAlert, TriangleAlert, Wrench } from "lucide-react";
import { downloadLogArchive, downloadLogs, fetchActivity, fetchDevices, fetchLogArchives, peek, peekActivity } from "../services/api";
import { Card, Empty } from "./ui";
import { LoadingStatus } from "./PageSkeleton";
import { cx } from "./format";

/**
 * Logs (Advanced → Logs, approved option A): filters on top (PC, type,
 * search), the last 7 days grouped by day, and on the right the older days,
 * zipped by the server before they're deleted. "Download" saves what the
 * filters show as a spreadsheet in a .zip; each archived day downloads too.
 */
const KINDS = [
  { id: "all", label: "Everything" },
  { id: "alerts", label: "Alerts" },
  { id: "fixes", label: "Fixes" },
  { id: "pcs", label: "PCs" },
  { id: "signin", label: "Sign-ins" },
  { id: "security", label: "Security" },
];

const ICONS = { signin: LogIn, alerts: TriangleAlert, fixes: Wrench, pcs: Monitor, security: ShieldAlert };

function iconFor(item) {
  if (item.kind === "alerts" && item.tone === "bad") return Flame;
  if (item.kind === "pcs" && item.title.startsWith("Daily")) return CalendarCheck;
  return ICONS[item.kind] || LogIn;
}

function dayLabel(date) {
  const today = new Date();
  const yesterday = new Date(today.getTime() - 86400000);
  if (date.toDateString() === today.toDateString()) return "Today";
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return date.toLocaleDateString([], { weekday: "long", day: "numeric", month: "short" });
}

const archiveLabel = (day) => new Date(`${day}T12:00:00Z`).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
const kb = (bytes) => (bytes < 1024 ? `${bytes} B` : `${Math.round(bytes / 1024)} KB`);

export function ActivityView({ onOpenAlert }) {
  const [kind, setKind] = useState("all");
  const [deviceId, setDeviceId] = useState("");
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  // Opens with what was loaded last time, then refreshes.
  const [pcs, setPcs] = useState(() => peek("devices")?.devices || []);
  const [state, setState] = useState(() => {
    const last = peekActivity({ kind: "all", deviceId: "", q: "" });
    return last ? { status: "ready", items: last.items || [] } : { status: "loading", items: [] };
  });
  const [archives, setArchives] = useState(() => peek("archives") || null);
  const [busy, setBusy] = useState(null); // "all" or an archived day
  const [downloadError, setDownloadError] = useState(null);

  // Search as you type, a moment after the last key.
  useEffect(() => {
    const timer = setTimeout(() => setQ(search), 300);
    return () => clearTimeout(timer);
  }, [search]);

  useEffect(() => {
    fetchDevices().then((res) => setPcs(res?.devices || [])).catch(() => {});
    fetchLogArchives().then((res) => setArchives(res)).catch(() => setArchives({ archives: [], kept_days: 90 }));
  }, []);

  useEffect(() => {
    let cancelled = false;
    const last = peekActivity({ kind, deviceId, q });
    setState((prev) => (last ? { status: "ready", items: last.items || [] } : { ...prev, status: "loading" }));
    fetchActivity({ kind, deviceId, q })
      .then((res) => !cancelled && setState({ status: "ready", items: res?.items || [] }))
      .catch((err) => !cancelled && setState({ status: "error", items: [], error: err.message }));
    return () => { cancelled = true; };
  }, [kind, deviceId, q]);

  const save = async (what) => {
    setBusy(what);
    setDownloadError(null);
    try {
      if (what === "all") await downloadLogs({ kind, deviceId, q });
      else await downloadLogArchive(what);
    } catch (err) {
      setDownloadError(err.message);
    } finally {
      setBusy(null);
    }
  };

  const groups = [];
  for (const item of state.items) {
    const at = new Date(item.at);
    const label = dayLabel(at);
    if (!groups.length || groups[groups.length - 1].label !== label) groups.push({ label, items: [] });
    groups[groups.length - 1].items.push({ ...item, time: at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) });
  }
  const filtered = kind !== "all" || deviceId || q.trim();

  return (
    <div className="page">
      <div className="logs">
        <Card className="pad col act">
          <div className="row ac wrap">
            <h3 className="act-title">Logs</h3>
            <span className="f1" />
            <span className="sub">Last 7 days in full</span>
            <button type="button" className="vd ic" onClick={() => save("all")} disabled={busy === "all" || !state.items.length}>
              <Download strokeWidth={1.9} aria-hidden="true" />
              {busy === "all" ? "Preparing…" : filtered ? "Download these" : "Download"}
            </button>
          </div>

          <div className="log-filters" role="group" aria-label="Filter the logs">
            <select aria-label="PC" value={deviceId} onChange={(e) => setDeviceId(e.target.value)}>
              <option value="">All PCs</option>
              {pcs.map((d) => <option key={d.id} value={d.id}>{d.device_name}</option>)}
            </select>
            <select aria-label="Type" value={kind} onChange={(e) => setKind(e.target.value)}>
              {KINDS.map((k) => <option key={k.id} value={k.id}>{k.label}</option>)}
            </select>
            <input type="search" aria-label="Search the logs" placeholder="Search, like CPU or fix" value={search}
              maxLength={80} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {downloadError && <p className="note w" role="alert">{downloadError}</p>}

          {state.status === "loading" && (
            <div className="sk-body">
              {[70, 55, 62, 48].map((w, i) => (
                <div key={i} className="sk-item" aria-hidden="true">
                  <span className="sk sk-ico" />
                  <span className="sk-col f1"><span className="sk" style={{ width: `${w}%`, height: 8 }} /><span className="sk" style={{ width: "35%", height: 6 }} /></span>
                </div>
              ))}
              <LoadingStatus text="Getting your logs…" />
            </div>
          )}
          {state.status === "error" && <p className="note w" role="alert">{state.error}</p>}
          {state.status === "ready" && groups.length === 0 && (
            filtered
              ? <Empty title="Nothing matches">Try another PC, type or search word.</Empty>
              : <Empty title="Your logs start here">Alerts, fixes, sign-ins and your PCs&apos; news from the last 7 days show up here.</Empty>
          )}

          {groups.map((g) => (
            <section key={g.label} className="act-day" aria-label={g.label}>
              <h4 className="act-day-title">{g.label}</h4>
              <ul className="act-list">
                {g.items.map((item) => {
                  const Icon = iconFor(item);
                  return (
                    <li key={item.id} className="act-row">
                      <span className={cx("act-ico", item.tone)} aria-hidden="true"><Icon strokeWidth={2} /></span>
                      <span className="act-text">
                        <b>{item.title}</b>
                        {item.detail && <span className="sub">{item.detail}</span>}
                      </span>
                      {item.alert_id && (
                        <button type="button" className="bk am-fix" onClick={() => onOpenAlert?.(item.alert_id)}>
                          <Wrench strokeWidth={2} aria-hidden="true" /> Fix
                        </button>
                      )}
                      <span className="sub act-time">{item.time}</span>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </Card>

        <Card className="pad col dk log-arch" aria-labelledby="log-arch-title">
          <h3 id="log-arch-title" className="t7">Archived days</h3>
          <span className="sub">
            Days older than a week are zipped to save space and kept for {archives?.kept_days || 90} days.
            Each downloads as a spreadsheet.
          </span>
          {!archives && <span className="sub" role="status">Loading…</span>}
          {archives && archives.archives.length === 0 && (
            <span className="sub">None yet. The first one appears when today&apos;s logs are a week old.</span>
          )}
          {archives && archives.archives.length > 0 && (
            <ul>
              {archives.archives.map((a) => (
                <li key={a.day}>
                  <span>{archiveLabel(a.day)} <span className="sub">· {a.entries} · {kb(a.size_bytes)}</span></span>
                  <button type="button" onClick={() => save(a.day)} disabled={busy === a.day}
                    aria-label={`Download the logs of ${archiveLabel(a.day)}`}>
                    {busy === a.day ? "…" : <Download strokeWidth={2} aria-hidden="true" width={16} height={16} />}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
