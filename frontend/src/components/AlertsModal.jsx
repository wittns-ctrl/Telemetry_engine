import React, { useEffect, useState } from "react";
import { ArrowLeft, Check, ShieldCheck, Sparkles, Wrench } from "lucide-react";
import { closeAlert, fetchDevices, fetchRecentAlerts, markAlertRead, markAllAlertsRead, peek, requestDiagnosis, requestFix } from "../services/api";
import { onFeed } from "../services/feed";
import { alertWords, sortAlerts } from "./alertWords";
import { AiScriptPanel } from "./AiScriptPanel";
import { DiagnosisPanel } from "./DiagnosisPanel";
import { FixOptions } from "./fixes";
import { timeAgo } from "./format";
import { Modal } from "./ui";
import { LoadingStatus } from "./PageSkeleton";

const clock = (iso) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

function lasted(from, to) {
  const minutes = Math.max(1, Math.round((new Date(to) - new Date(from)) / 60000));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  return minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`;
}

/** Option A: is it still happening, or when did it stop and for how long. */
export function AlertState({ alert }) {
  if (alert.is_active !== false) {
    return <span className="am-state on">Still happening · since {clock(alert.created_at)}</span>;
  }
  const end = alert.resolved_at || alert.last_breach_at || alert.created_at;
  const how = alert.resolved_reason === "closed_by_user" ? "Closed by you" : "Stopped";
  return <span className="am-state off">{how} {clock(end)} · lasted {lasted(alert.created_at, end)}</span>;
}

/**
 * What the window lists: alerts not read yet, and anything still happening
 * (read or not, an ongoing problem never drops out of sight). Read alerts
 * that have stopped stay in Logs.
 */
const shown = (a) => !a.read_at || a.is_active !== false;

/** Still-happening first (worst first), then the ones that stopped, newest first. */
function order(list) {
  const on = sortAlerts(list.filter((a) => a.is_active !== false));
  const off = list.filter((a) => a.is_active === false)
    .sort((a, b) => new Date(b.resolved_at || b.created_at) - new Date(a.resolved_at || a.created_at));
  return [...on, ...off];
}

/**
 * The bell's window (approved option B), in two steps: every open alert on
 * the user's PCs in plain words, each with "How to fix"; that turns the
 * window into the alert's fix options, with a back arrow and "Why is this
 * happening?" (the AI diagnosis).
 *
 * initialAlertId (from a PC notification's link) opens that alert's fixes
 * with its diagnosis already on the way; if it has cleared since, the list
 * says so.
 */
export function AlertsModal({ onClose, onOpenLogs, initialAlertId = null }) {
  // Opens with what was loaded last time, then refreshes.
  const [alerts, setAlerts] = useState(() => (peek("recentAlerts") ? order(peek("recentAlerts").filter(shown)) : null));
  const [devices, setDevices] = useState(() => Object.fromEntries((peek("devices")?.devices || []).map((d) => [d.id, d])));
  const [error, setError] = useState(null);
  const [openId, setOpenId] = useState(null);
  const [sent, setSent] = useState(null);
  const [diagnosis, setDiagnosis] = useState({});
  const [linkedGone, setLinkedGone] = useState(false);

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchRecentAlerts(), fetchDevices().catch(() => null)])
      .then(([list, res]) => {
        if (cancelled) return;
        // The alert a PC notification links to is shown even if it was read.
        setAlerts(order(list.filter((a) => shown(a) || a.id === initialAlertId)));
        setDevices(Object.fromEntries((res?.devices || []).map((d) => [d.id, d])));
        if (initialAlertId) {
          const linked = list.find((a) => a.id === initialAlertId);
          if (linked) {
            openOne(linked);
          } else {
            setLinkedGone(true);
          }
        }
      })
      .catch((err) => !cancelled && setError(err.message));
    return () => { cancelled = true; };
    // Loads once per opening; initialAlertId only matters for that first load.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // New, updated and just-stopped alerts, and reads from other pages, as they happen.
  useEffect(() => onFeed((msg) => {
    if (msg.type === "alerts" && Array.isArray(msg.alerts)) {
      setAlerts((prev) => {
        if (!prev) return prev;
        const incoming = new Map(msg.alerts.map((a) => [a.id, { ...a, device_id: a.device_id || msg.device_id }]));
        const kept = prev.map((a) => (incoming.has(a.id) ? { ...a, ...incoming.get(a.id) } : a));
        const added = [...incoming.values()].filter((a) => !prev.some((x) => x.id === a.id));
        return order([...added, ...kept]);
      });
    } else if (msg.type === "alerts_read") {
      const ids = new Set(msg.ids || []);
      setAlerts((prev) => {
        if (!prev) return prev;
        const marked = prev.map((a) => (msg.all || ids.has(a.id) ? { ...a, read_at: a.read_at || msg.read_at } : a));
        // "Mark all as read" on another page clears the stopped ones here too.
        return msg.all ? marked.filter(shown) : marked;
      });
    }
  }), []);

  // Opening an alert marks it read.
  const openOne = (a) => {
    setOpenId(a.id);
    if (!diagnosis[a.id]) diagnose(a);
    if (!a.read_at) {
      setAlerts((prev) => prev && prev.map((x) => (x.id === a.id ? { ...x, read_at: new Date().toISOString() } : x)));
      markAlertRead(a.id).catch(() => {});
    }
  };

  const [readingAll, setReadingAll] = useState(false);
  const readAll = async () => {
    setReadingAll(true);
    try {
      await markAllAlertsRead();
      const now = new Date().toISOString();
      // Read and stopped: off the list (still in Logs). Ongoing ones stay.
      setAlerts((prev) => prev && prev.map((a) => ({ ...a, read_at: a.read_at || now })).filter(shown));
    } catch (err) {
      setError(err.message);
    } finally {
      setReadingAll(false);
    }
  };

  const deviceOf = (a) => devices[a.device_id] || { id: a.device_id, device_name: "Your PC" };
  const open = alerts?.find((a) => a.id === openId) || null;

  const back = () => { setOpenId(null); setSent(null); setCloseError(null); };

  // "I've dealt with this": closes the alert. If the reading is still over
  // its limit, Lectio raises it again later.
  const [closing, setClosing] = useState(false);
  const [closeError, setCloseError] = useState(null);
  const dismiss = async (a) => {
    setClosing(true);
    setCloseError(null);
    try {
      await closeAlert(a.id);
      const now = new Date().toISOString();
      setAlerts((prev) => order(prev.map((x) => (x.id === a.id
        ? { ...x, is_active: false, resolved_at: now, resolved_reason: "closed_by_user" } : x))));
      back();
    } catch (err) {
      setCloseError(err.message);
    } finally {
      setClosing(false);
    }
  };

  const diagnose = async (a) => {
    setDiagnosis((prev) => ({ ...prev, [a.id]: { status: "loading" } }));
    try {
      const report = await requestDiagnosis(a.id, a.device_id);
      setDiagnosis((prev) => ({ ...prev, [a.id]: { status: "ready", report } }));
    } catch (err) {
      setDiagnosis((prev) => ({ ...prev, [a.id]: { status: "error", error: err } }));
    }
  };

  // Step 2: one alert and the ways to fix it.
  if (open) {
    const device = deviceOf(open);
    const words = alertWords(open, device.device_name);
    return (
      <Modal
        onClose={onClose}
        title={(
          <span className="am-head">
            {/* The window stays open between steps, so move focus here by hand. */}
            {/* eslint-disable-next-line jsx-a11y/no-autofocus */}
            <button type="button" className="modal-x am-back" onClick={back} aria-label="Back to all alerts" autoFocus>
              <ArrowLeft strokeWidth={2} aria-hidden="true" />
            </button>
            {words.title}
          </span>
        )}
      >
        <p className="txt">{words.detail} · {timeAgo(open.created_at)}</p>
        <div><AlertState alert={open} /></div>
        {open.is_active === false && (
          <p className="sub">This has stopped. You can still see why it happened and fix the cause, so it doesn&apos;t come back.</p>
        )}
        {sent === open.id ? (
          <p className="ap-sent" role="status">Fix sent to {device.device_name}. You can follow it on My Devices.</p>
        ) : (
          <FixOptions
            key={open.id}
            device={device}
            alert={open}
            confirm={false}
            onFix={async ({ fixId }) => {
              await requestFix(device.id, { fixId, alertId: open.id });
              setSent(open.id);
            }}
          />
        )}
        {/* Solve with AI (design A); not for a PC that's offline: it couldn't run anything. */}
        {open.rule_name !== "PC_OFFLINE_CRITICAL" && <AiScriptPanel key={`ai-${open.id}`} device={device} alert={open} />}
        {diagnosis[open.id] && <DiagnosisPanel state={diagnosis[open.id]} onRetry={() => diagnose(open)} />}
        <div className="row ac wrap">
          {!diagnosis[open.id] && (
            <button type="button" className="bk ol" onClick={() => diagnose(open)}>
              <Sparkles strokeWidth={1.9} aria-hidden="true" /> Why is this happening?
            </button>
          )}
          {open.is_active !== false && <button
            type="button"
            className="bk ol"
            onClick={() => dismiss(open)}
            disabled={closing}
            title="If the reading is still over its limit, Lectio raises the alert again."
          >
            <Check strokeWidth={2} aria-hidden="true" /> {closing ? "Closing…" : "I've dealt with this"}
          </button>}
        </div>
        {closeError && <p className="note w" role="alert">{closeError}</p>}
      </Modal>
    );
  }

  // Step 1: the list (option A): every alert of the last 7 days with a status pill.
  const count = alerts?.length || 0;
  const happening = alerts ? alerts.filter((a) => a.is_active !== false).length : 0;
  const unread = alerts ? alerts.filter((a) => !a.read_at).length : 0;
  return (
    <Modal title="Alerts" onClose={onClose}>
      {error && <p className="note w" role="alert">{error}</p>}
      {linkedGone && (
        <p className="note" role="status">The alert from your PC&apos;s notification has already cleared, or was closed.</p>
      )}
      {!error && !alerts && (
        <div className="sk-body">
          {[68, 54, 60].map((w, i) => (
            <div key={i} className="sk-item" aria-hidden="true">
              <span className="sk sk-ico" />
              <span className="sk-col f1"><span className="sk" style={{ width: `${w}%`, height: 8 }} /><span className="sk" style={{ width: "40%", height: 6 }} /></span>
            </div>
          ))}
          <LoadingStatus text="Getting your alerts…" />
        </div>
      )}
      {alerts && happening === 0 && (
        <div className="am-calm">
          <ShieldCheck strokeWidth={1.9} aria-hidden="true" />
          <p className="txt">Nothing needs a look right now. Lectio will tell you the moment something goes wrong.</p>
        </div>
      )}
      {count > 0 && (
        <>
          <div className="am-top">
            <p className="sub">
              {`${happening} still happening · ${count - happening} stopped, not read yet`}
              {unread > 0 ? ` · ${unread} unread` : ""}
            </p>
            <button type="button" className="am-readall" onClick={readAll} disabled={!unread || readingAll}>
              {readingAll ? "Marking…" : "Mark all as read"}
            </button>
          </div>
          <ul className="am-list">
            {alerts.map((a) => {
              const words = alertWords(a, deviceOf(a).device_name);
              return (
                <li key={a.id} className={`am-row${a.read_at ? "" : " unread"}${a.is_active === false ? " done" : ""}`}>
                  <span className={`am-dot ${a.severity === "INFO" ? "info" : ""}`} aria-hidden="true" />
                  <div className="am-text">
                    <b>{words.title}</b>
                    <span className="sub">
                      <span className="sr-only">{a.read_at ? "" : "Unread. "}{a.severity === "CRITICAL" ? "Critical. " : a.severity === "WARNING" ? "Warning. " : ""}</span>
                      {words.detail}
                    </span>
                    <AlertState alert={a} />
                  </div>
                  <button type="button" className="bk am-fix" onClick={() => openOne(a)}>
                    <Wrench strokeWidth={2} aria-hidden="true" /> {a.is_active === false ? "Cause and fix" : "Fix"}
                  </button>
                </li>
              );
            })}
          </ul>
        </>
      )}
      {alerts && onOpenLogs && (
        <p className="sub">
          Alerts you&apos;ve read are kept in{" "}
          <button type="button" className="am-readall" onClick={onOpenLogs}>Logs</button>.
        </p>
      )}
    </Modal>
  );
}
