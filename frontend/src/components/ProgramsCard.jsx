import React, { useEffect, useMemo, useState } from "react";
import { ListTree } from "lucide-react";
import { watchPrograms } from "../services/api";
import { onFeed } from "../services/feed";

/**
 * "Top programs right now" (approved option B). Collapsed it shows the
 * busiest few from the latest reading, with "Show all programs". Expanded,
 * the same card lists every running program, live: the website asks the PC
 * for its full list (renewed every 30 s while open) and the PC sends it every
 * 5 seconds; nothing is stored. Search by name, sort by any column.
 */
const TOP = 6;
const RENEW_MS = 30000;
const NO_ANSWER_MS = 30000;

const fmtMb = (mb) => (mb === null || mb === undefined ? "—" : mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${Math.round(mb)} MB`);
const fmtRate = (bytes) => (bytes === null || bytes === undefined ? "—" : `${(bytes / 1e6).toFixed(1)} MB/s`);

const COLUMNS = [
  { key: "name", label: "Name" },
  { key: "cpu_percent", label: "CPU" },
  { key: "memory_mb", label: "Memory" },
  { key: "disk_bytes_per_s", label: "Disk" },
];

function Rows({ rows }) {
  return rows.map((p) => (
    <tr key={`${p.pid}-${p.name}`}>
      <td className="cut" title={`${p.name} (PID ${p.pid})`}>{p.name}</td>
      <td>{p.cpu_percent.toFixed(1)}%</td>
      <td>{fmtMb(p.memory_mb)}</td>
      <td>{fmtRate(p.disk_bytes_per_s)}</td>
    </tr>
  ));
}

export function ProgramsCard({ processes, device, paused }) {
  const [expanded, setExpanded] = useState(false);
  const [full, setFull] = useState(null); // { processes, at }
  const [noAnswer, setNoAnswer] = useState(false);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState({ key: "cpu_percent", desc: true });
  const deviceId = device?.id;

  // While open: ask the PC for its full list, again every 30 s.
  useEffect(() => {
    if (!expanded || !deviceId) return undefined;
    let cancelled = false;
    const ask = () => watchPrograms(deviceId)
      .then((r) => { if (!cancelled && r?.latest) setFull((prev) => prev || r.latest); })
      .catch((err) => !cancelled && setError(err.message));
    ask();
    const renew = setInterval(ask, RENEW_MS);
    const late = setTimeout(() => !cancelled && setNoAnswer(true), NO_ANSWER_MS);
    return () => { cancelled = true; clearInterval(renew); clearTimeout(late); };
  }, [expanded, deviceId]);

  useEffect(() => onFeed((msg) => {
    if (msg.type === "processes" && msg.device_id === deviceId) {
      setFull({ processes: msg.processes || [], at: msg.at });
      setNoAnswer(false);
    }
  }), [deviceId]);

  const close = () => { setExpanded(false); setFull(null); setNoAnswer(false); setError(null); setQuery(""); };

  // What we have right now: the full list once the PC sends it, until then
  // the busiest programs from the latest reading.
  const partial = !full;
  const shown = useMemo(() => {
    const list = full?.processes || processes || [];
    const words = query.trim().toLowerCase();
    const found = words ? list.filter((p) => p.name.toLowerCase().includes(words)) : list;
    const { key, desc } = sort;
    // Busiest first: by the chosen column, then whichever uses more processor,
    // memory and disk.
    const tie = ["cpu_percent", "memory_mb", "disk_bytes_per_s"].filter((k) => k !== key);
    return [...found].sort((a, b) => {
      const x = a[key] ?? -1;
      const y = b[key] ?? -1;
      let order = key === "name" ? String(x).localeCompare(String(y)) : x - y;
      if (desc) order = -order;
      for (const k of tie) {
        if (order !== 0) break;
        order = (b[k] ?? -1) - (a[k] ?? -1);
      }
      return order;
    });
  }, [full, processes, query, sort]);

  const top = processes || [];
  const name = device?.device_name || "this PC";

  if (!expanded) {
    return (
      <article className="card r2 dk proc-card">
        <h3><ListTree strokeWidth={1.9} aria-hidden="true" /> Top programs right now</h3>
        {top.length === 0 ? (
          <p className="foot">This PC hasn&apos;t sent its process list yet. It arrives with the next reading from an up-to-date agent.</p>
        ) : (
          <table className="proc-table">
            <thead>
              <tr>{COLUMNS.map((c) => <th key={c.key} scope="col">{c.label}</th>)}</tr>
            </thead>
            <tbody><Rows rows={top.slice(0, TOP)} /></tbody>
          </table>
        )}
        {deviceId && (
          <button type="button" className="proc-more" onClick={() => setExpanded(true)}>Show all programs</button>
        )}
      </article>
    );
  }

  const sortBy = (key) => setSort((s) => (s.key === key ? { key, desc: !s.desc } : { key, desc: key !== "name" }));
  return (
    <article className="card r2 dk proc-card is-open">
      <h3>
        <ListTree strokeWidth={1.9} aria-hidden="true" />
        {partial ? "Busiest programs" : `All programs · ${full.processes.length}`}
        {full && !paused && <span className="proc-live">Live</span>}
      </h3>
      <input type="search" className="proc-search" placeholder="Search programs" aria-label="Search programs"
        value={query} onChange={(e) => setQuery(e.target.value)} />

      {error && <p className="foot" role="alert">{error}</p>}
      {partial && !error && (
        <p className="proc-note" role="status">
          {paused
            ? `${name} isn't reporting right now: these are the busiest programs from its last reading.`
            : noAnswer
              ? `Showing the busiest programs from the latest reading. To list every program, ${name} needs Lectio agent 1.7.0 or later (it updates itself within a few hours of the release).`
              : `Showing the busiest programs now; the full list from ${name} follows in a few seconds.`}
        </p>
      )}

      {shown.length === 0 && !query && (
        <p className="foot">No programs reported yet. They arrive with the next reading.</p>
      )}
      {(shown.length > 0 || query) && (
        <div className="proc-scroll">
          <table className="proc-table">
            <thead>
              <tr>
                {COLUMNS.map((c) => (
                  <th key={c.key} scope="col" aria-sort={sort.key === c.key ? (sort.desc ? "descending" : "ascending") : "none"}>
                    <button type="button" className="proc-sort" onClick={() => sortBy(c.key)}>
                      {c.label}{sort.key === c.key ? (sort.desc ? " ▾" : " ▴") : ""}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <Rows rows={shown} />
              {shown.length === 0 && <tr><td colSpan={4} className="proc-none">No program matches “{query}”.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      <button type="button" className="proc-more" onClick={close}>Show fewer programs</button>
    </article>
  );
}
