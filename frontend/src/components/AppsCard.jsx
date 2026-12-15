import React, { useCallback, useEffect, useMemo, useState } from "react";
import { HardDrive, HelpCircle, Package, RefreshCw } from "lucide-react";
import { checkAppsNow, fetchApps } from "../services/api";
import { onFeed } from "../services/feed";
import { biggest, fmtChecked, fmtInstalled, fmtSize } from "./appSizes";

/**
 * "Apps using the most space" (approved design A, My PCs → Storage tab).
 * The PC sends every installed app with the size Windows records for it, once
 * a day; "Check now" asks for a fresh list, which arrives within seconds.
 * Search by name, sort by size, name or install date; the six biggest show
 * first, "Show all" lists the rest. Read-only: nothing is removed from here.
 */
const TOP = 6;
const NO_ANSWER_MS = 60000;

const SORTS = [
  { id: "size", label: "Sort: size" },
  { id: "name", label: "Sort: name" },
  { id: "installed", label: "Sort: newest" },
];

function order(apps, sort) {
  const list = [...apps];
  if (sort === "name") return list.sort((a, b) => a.name.localeCompare(b.name));
  if (sort === "installed") return list.sort((a, b) => (b.installed_on || "").localeCompare(a.installed_on || ""));
  return list.sort((a, b) => (b.size_mb ?? -1) - (a.size_mb ?? -1) || a.name.localeCompare(b.name));
}

export function AppsCard({ device, paused }) {
  const deviceId = device?.id;
  const name = device?.device_name || "this PC";
  const [data, setData] = useState(null); // { apps, checked_at, checking }
  const [error, setError] = useState(null);
  const [asked, setAsked] = useState(false);     // "Check now" pressed, list not here yet
  const [noAnswer, setNoAnswer] = useState(false);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("size");
  const [all, setAll] = useState(false);

  const load = useCallback(() => {
    if (!deviceId) return Promise.resolve();
    return fetchApps(deviceId)
      .then((r) => { setData(r); setError(null); })
      .catch((err) => setError(err.message));
  }, [deviceId]);

  useEffect(() => {
    setData(null); setAsked(false); setNoAnswer(false); setQuery(""); setAll(false);
    load();
  }, [load]);

  // A new list from the PC (daily, or the answer to "Check now").
  useEffect(() => onFeed((msg) => {
    if (msg.type === "apps" && msg.device_id === deviceId) {
      setAsked(false);
      setNoAnswer(false);
      load();
    }
  }), [deviceId, load]);

  useEffect(() => {
    if (!asked) return undefined;
    const late = setTimeout(() => setNoAnswer(true), NO_ANSWER_MS);
    return () => clearTimeout(late);
  }, [asked]);

  const checkNow = () => {
    setAsked(true);
    setNoAnswer(false);
    setError(null);
    checkAppsNow(deviceId).catch((err) => { setAsked(false); setError(err.message); });
  };

  const apps = useMemo(() => data?.apps || [], [data]);
  const max = biggest(apps, 1)[0]?.size_mb || 1;
  const totalMb = apps.reduce((sum, a) => sum + (a.size_mb || 0), 0);
  const shown = useMemo(() => {
    const words = query.trim().toLowerCase();
    const found = words ? apps.filter((a) => a.name.toLowerCase().includes(words)) : apps;
    return order(found, sort);
  }, [apps, query, sort]);
  const rows = all || query ? shown : shown.slice(0, TOP);
  const checking = asked || data?.checking;

  return (
    <article className="card apps-card">
      <div className="apps-head">
        <div className="f1">
          <h2>Apps using the most space</h2>
          {data?.checked_at && (
            <span className="sub">
              {apps.length} apps · {fmtSize(totalMb) || "0 MB"} in all · checked {fmtChecked(data.checked_at)}
            </span>
          )}
        </div>
        <button type="button" className="bk" onClick={checkNow} disabled={checking || paused} aria-busy={checking}>
          <RefreshCw strokeWidth={2} aria-hidden="true" className={checking ? "spin" : undefined} />
          {checking ? "Checking…" : "Check now"}
        </button>
      </div>

      {error && <p className="note w" role="alert">{error}</p>}
      {paused && <p className="apps-msg">{name} isn&apos;t reporting right now, so it can&apos;t check. This is its last list.</p>}
      {checking && !noAnswer && <p className="apps-msg" role="status">Asking {name} for its apps. This takes a few seconds.</p>}
      {noAnswer && (
        <p className="apps-msg" role="status">
          No answer from {name} yet. It may be busy, or need Lectio agent 1.9.0 or later (it updates itself within a few hours of a release).
        </p>
      )}

      {data && !data.checked_at && !checking && (
        <div className="empty">
          <b>No app list yet</b>
          <span>{name} sends its list about a minute after Lectio starts, then once a day. Press Check now to ask for it.</span>
        </div>
      )}

      {apps.length > 0 && (
        <>
          <div className="apps-tools">
            <input type="search" className="apps-search" placeholder="Search apps" aria-label="Search apps"
              value={query} onChange={(e) => setQuery(e.target.value)} />
            <select className="apps-sort" aria-label="Sort apps" value={sort} onChange={(e) => setSort(e.target.value)}>
              {SORTS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
          </div>
          <table className="apps-table">
            <thead>
              <tr><th scope="col" aria-label="Icon" /><th scope="col">Name</th><th scope="col">Size</th><th scope="col">Installed</th></tr>
            </thead>
            <tbody>
              {rows.map((a) => {
                const size = fmtSize(a.size_mb);
                return (
                  <tr key={a.name}>
                    <td>
                      <span className={size ? "apps-ico" : "apps-ico none"} aria-hidden="true">
                        {size ? <Package strokeWidth={1.9} /> : <HelpCircle strokeWidth={1.9} />}
                      </span>
                    </td>
                    <td>
                      <span className="apps-name" title={a.publisher ? `${a.name} · ${a.publisher}` : a.name}>{a.name}</span>
                      {size
                        ? <span className="apps-bar" aria-hidden="true"><i style={{ width: `${Math.max(1.5, (a.size_mb / max) * 100)}%` }} /></span>
                        : <span className="sub">Size not reported by Windows</span>}
                    </td>
                    <td>{size || "—"}</td>
                    <td className="sub">{fmtInstalled(a.installed_on)}</td>
                  </tr>
                );
              })}
              {rows.length === 0 && <tr><td colSpan={4} className="apps-none">No app matches “{query}”.</td></tr>}
            </tbody>
          </table>
          {!query && shown.length > TOP && (
            <button type="button" className="vd apps-all" onClick={() => setAll((v) => !v)}>
              {all ? "Show fewer apps" : `Show all ${shown.length} apps`}
            </button>
          )}
        </>
      )}
      {!data && !error && (
        <p className="apps-msg" role="status"><HardDrive strokeWidth={1.9} aria-hidden="true" /> Loading the app list…</p>
      )}
    </article>
  );
}
