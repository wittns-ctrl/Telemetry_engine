import React, { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { onFeed } from "../services/feed";

/**
 * "Your PC's Lectio agent was updated": a small dark notice in the corner
 * (the approved corner-notice style) when a PC starts reporting with a new
 * agent version, usually after updating itself. It goes away by itself after
 * SHOW_MS, or with Close. The same news stays in Logs.
 */
const SHOW_MS = 20000;

export function UpdateNotice() {
  const [queue, setQueue] = useState([]);

  useEffect(() => onFeed((msg) => {
    if (msg.type !== "agent_updated" || !msg.version) return;
    setQueue((prev) => [...prev.filter((n) => n.device_id !== msg.device_id), msg]);
  }), []);

  const current = queue[0];
  const key = current ? `${current.device_id}:${current.version}` : null;
  useEffect(() => {
    if (!key) return undefined;
    const timer = setTimeout(() => setQueue((prev) => prev.slice(1)), SHOW_MS);
    return () => clearTimeout(timer);
  }, [key]);

  if (!current) return null;
  return (
    <div className="net-off" role="status">
      <RefreshCw strokeWidth={2} aria-hidden="true" />
      <span>
        <b>{current.device_name || "Your PC"}</b>&apos;s Lectio agent was updated to {current.version}
        {current.previous ? ` (from ${current.previous})` : ""}. Nothing for you to do.
      </span>
      <button type="button" onClick={() => setQueue((prev) => prev.slice(1))}>Close</button>
    </div>
  );
}
