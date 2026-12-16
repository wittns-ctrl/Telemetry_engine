import { useEffect, useState } from "react";
import { onFeed } from "../services/feed";
import { isAccountPaused } from "./billing";

/**
 * Whether a PC is reporting, and if not why (approved option A: a dark banner
 * and grey "Paused" readings). Two sources:
 *   - the server's status for the PC (app/services/pc_status.py), kept
 *     current by the account feed: agent stopped, PC off, asleep, offline;
 *   - the age of the newest reading on screen: nothing for STALE_MS also
 *     counts as paused, so the page never shows old readings as live.
 */
const STALE_MS = 45000;

const clock = (iso) => (iso ? new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");

function words(status, name, since) {
  const at = clock(since);
  switch (status) {
    case "agent_stopped":
      return { title: `The Lectio agent on ${name} stopped${at ? ` at ${at}` : ""}`,
        text: "Readings are paused. Restart the PC, or run lectio-agent start on it, to resume." };
    case "pc_off":
      return { title: `${name} was shut down${at ? ` at ${at}` : ""}`, text: "Readings resume when it's switched on again." };
    case "asleep":
      return { title: `${name} went to sleep${at ? ` at ${at}` : ""}`, text: "Readings resume when it wakes up." };
    default:
      return { title: `${name} stopped reporting${at ? ` at ${at}` : ""}`,
        text: "It may have lost its internet connection, crashed or lost power. Readings resume when it's back." };
  }
}

/** { paused, title, text } for the PC, given the timestamp of the newest reading shown. */
export function usePcState(device, lastReadingAt) {
  const [pushed, setPushed] = useState(null); // { id, status, since } from the feed
  const [now, setNow] = useState(() => Date.now());
  const id = device?.id;

  useEffect(() => onFeed((msg) => {
    if (msg.type === "device_status" && msg.device_id === id) {
      setPushed({ id, status: msg.status, since: msg.since, backlog: msg.backlog });
    }
  }), [id]);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(timer);
  }, []);

  if (!device) return { paused: false };
  const fromFeed = pushed?.id === id ? pushed : null;
  const status = fromFeed?.status || device.status;
  const since = fromFeed ? fromFeed.since : device.status_since;
  const last = lastReadingAt ? new Date(lastReadingAt).getTime() : 0;
  const fresh = last && now - last < STALE_MS;
  // The trial ended without a plan: the server stores nothing new.
  if (isAccountPaused() && !fresh) {
    return { paused: true, status: "billing", title: `${device.device_name}'s readings are paused`,
      text: "Your free trial has ended, so new readings and alerts aren't stored. Subscribe in Settings > Billing to start them again." };
  }
  // Online and uploading the readings it saved while it was offline.
  if (status === "catching_up") {
    const left = fromFeed?.backlog ?? device.backlog ?? 0;
    const about = left > 0 ? `about ${left.toLocaleString()} readings` : "the readings";
    return {
      paused: !fresh, catchingUp: true, status,
      title: `${device.device_name} is back online and catching up`,
      text: fresh
        ? `These readings are live. It's also uploading ${about} it saved while it was offline; graphs fill in as they arrive.`
        : `It's uploading ${about} it saved while it was offline. Live readings show here in a moment.`,
    };
  }
  // A reading newer than the server's "stopped" means it's back.
  const stoppedAfterReading = status && status !== "online" && status !== "never" && !(fresh && since && last > new Date(since).getTime());
  if (stoppedAfterReading) return { paused: true, status, ...words(status, device.device_name, since || lastReadingAt) };
  if (last && !fresh) return { paused: true, status: "offline", ...words("offline", device.device_name, lastReadingAt) };
  return { paused: false, status: "online" };
}
