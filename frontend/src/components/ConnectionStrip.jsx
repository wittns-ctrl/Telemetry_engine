import React, { useCallback, useEffect, useState } from "react";
import { CloudOff, WifiOff } from "lucide-react";
import { SERVER_REACHABLE_EVENT, pingServer } from "../services/api";

/**
 * Internet lost (approved option A): a dark strip across the top of every
 * page. It says which of the two it is: this device has no internet, or
 * Lectio's server can't be reached. It checks again every 15 seconds and
 * goes away by itself once things work.
 */
const CHECK_EVERY_MS = 15000;

export function ConnectionStrip() {
  const [online, setOnline] = useState(() => navigator.onLine !== false);
  const [serverOk, setServerOk] = useState(true);
  const [checking, setChecking] = useState(false);

  const check = useCallback(async () => {
    setChecking(true);
    const ok = await pingServer();
    setServerOk(ok);
    setChecking(false);
    if (ok) window.dispatchEvent(new Event("online")); // views reconnect their live feeds
  }, []);

  useEffect(() => {
    const on = () => { setOnline(true); check(); };
    const off = () => setOnline(false);
    const server = (e) => setServerOk(Boolean(e.detail));
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    window.addEventListener(SERVER_REACHABLE_EVENT, server);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
      window.removeEventListener(SERVER_REACHABLE_EVENT, server);
    };
  }, [check]);

  const down = !online || !serverOk;
  useEffect(() => {
    if (!down || !online) return undefined;
    const timer = setInterval(check, CHECK_EVERY_MS);
    return () => clearInterval(timer);
  }, [down, online, check]);

  if (!down) return null;
  const Icon = online ? CloudOff : WifiOff;
  const text = online
    ? "Lectio's server can't be reached right now. Your readings are safe and show up when it's back."
    : "Your internet is down. Readings resume when it's back.";
  return (
    <div className="net-strip" role="alert">
      <Icon strokeWidth={1.9} aria-hidden="true" />
      <span className="f1">{text}</span>
      {online && (
        <button type="button" className="vd" onClick={check} disabled={checking}>
          {checking ? "Checking…" : "Try again"}
        </button>
      )}
    </div>
  );
}
