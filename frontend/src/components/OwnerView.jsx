import React, { useCallback, useEffect, useMemo, useState } from "react";
import { CalendarCheck, Monitor, Users, Wifi } from "lucide-react";
import { fetchOwnerOverview } from "../services/api";
import { Card, Empty, Stat } from "./ui";
import { cx, timeAgo } from "./format";

/**
 * The owner page (approved design A + C, without the sign-ups chart): four
 * totals, then every account with a search box, "Online only", and the
 * selected account's summary beside the list. Only accounts in OWNER_EMAILS
 * see it (the API answers 404 to anyone else). Accounts and activity only:
 * no PC's readings, location or apps.
 */
const REFRESH_MS = 30000;

const day = (iso) =>
  iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—";
const shortDay = (iso) => (iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "—");
const seen = (p) => (p.online ? "Now" : p.last_seen ? timeAgo(p.last_seen) : "Never");

function pcsText(p) {
  if (!p.pcs) return "No PC linked yet";
  const linked = `${p.pcs} linked`;
  if (p.pcs_reporting === p.pcs) return `${linked} · ${p.pcs === 1 ? "reporting" : "all reporting"}`;
  if (!p.pcs_reporting) return `${linked} · quiet${p.pcs_last_seen ? ` since ${timeAgo(p.pcs_last_seen)}` : ""}`;
  return `${linked} · ${p.pcs_reporting} reporting, ${p.pcs - p.pcs_reporting} quiet`;
}

function Dot({ on }) {
  return <i className={cx("own-dot", on && "on")} aria-hidden="true" />;
}

export function OwnerView() {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [query, setQuery] = useState("");
  const [onlineOnly, setOnlineOnly] = useState(false);
  const [selectedId, setSelectedId] = useState(null);

  const load = useCallback(() => {
    fetchOwnerOverview()
      .then((d) => { setData(d); setError(null); })
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  const people = useMemo(() => data?.people || [], [data]);
  const shown = useMemo(() => {
    const words = query.trim().toLowerCase();
    return people.filter((p) => (!words || p.email.toLowerCase().includes(words)) && (!onlineOnly || p.online));
  }, [people, query, onlineOnly]);
  // The panel follows the list: an account hidden by the search or "Online only" isn't shown beside it.
  const selected = shown.find((p) => p.id === selectedId) || shown[0] || null;

  if (!data) {
    return error
      ? <Card className="own-card"><p className="note w" role="alert">{error}</p></Card>
      : <Card className="own-card"><p className="own-muted">Loading accounts…</p></Card>;
  }

  const share = data.accounts ? Math.round((100 * data.active_this_week) / data.accounts) : 0;

  return (
    <div className="own">
      {error && <p className="note w" role="alert">Couldn&apos;t refresh: {error}</p>}
      <div className="g4">
        <Stat label="Accounts" value={data.accounts.toLocaleString("en-US")} icon={Users}
          sub={data.new_this_week ? <span className="own-up">+{data.new_this_week} this week</span> : "None new this week"} />
        <Stat label="Online now" value={data.online_now.toLocaleString("en-US")} icon={Wifi}
          sub={`Used Lectio in the last ${data.online_minutes} min`} />
        <Stat label="PCs reporting" value={data.pcs_reporting.toLocaleString("en-US")} icon={Monitor}
          sub={`Of ${data.pcs_linked.toLocaleString("en-US")} linked`} />
        <Stat label="Active this week" value={data.active_this_week.toLocaleString("en-US")} icon={CalendarCheck}
          sub={`${share}% of accounts`} />
      </div>

      <div className="own-grid">
        <Card className="own-card">
          <div className="own-tools">
            <input
              type="search"
              className="apps-search"
              placeholder="Search accounts"
              aria-label="Search accounts by email"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <button type="button" className={cx("own-toggle", onlineOnly && "on")} aria-pressed={onlineOnly}
              onClick={() => setOnlineOnly((v) => !v)}>
              Online only
            </button>
          </div>

          {shown.length ? (
            <table className="own-table">
              <thead>
                <tr><th scope="col">Account</th><th scope="col">Joined</th><th scope="col">Last seen</th><th scope="col">PCs</th></tr>
              </thead>
              <tbody>
                {shown.map((p) => (
                  <tr key={p.id} className={cx(selected?.id === p.id && "sel")} onClick={() => setSelectedId(p.id)}>
                    <td>
                      <button type="button" className="own-pick" onClick={() => setSelectedId(p.id)}
                        aria-pressed={selected?.id === p.id} aria-label={`${p.email}, ${p.online ? "online" : "offline"}`}>
                        <Dot on={p.online} /><span>{p.email}</span>
                      </button>
                    </td>
                    <td>{shortDay(p.joined)}</td>
                    <td>{seen(p)}</td>
                    <td>{p.pcs}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <Empty title={onlineOnly ? "Nobody is online right now" : "No account matches"}>
              {query ? "Try part of the email address." : null}
            </Empty>
          )}
          <p className="own-muted">
            {data.accounts} accounts · {data.online_now} online · showing {shown.length}
          </p>
        </Card>

        <Card className="own-card own-detail" aria-live="polite">
          {selected ? (
            <>
              <h2>{selected.email}</h2>
              <dl>
                <dt>Joined</dt><dd>{day(selected.joined)}</dd>
                <dt>Last seen</dt><dd><Dot on={selected.online} />{selected.online ? "Online now" : seen(selected)}</dd>
                <dt>PCs</dt><dd>{pcsText(selected)}</dd>
                <dt>Agent</dt><dd>{selected.agent_versions.length ? selected.agent_versions.join(", ") : "—"}</dd>
              </dl>
              <p className="own-muted own-private">Their readings, location and apps stay private.</p>
            </>
          ) : (
            <p className="own-muted">Pick an account to see its summary.</p>
          )}
        </Card>
      </div>
    </div>
  );
}
