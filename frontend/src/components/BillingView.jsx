import React, { useCallback, useEffect, useState } from "react";
import { CreditCard, Download, Receipt, Sparkles } from "lucide-react";
import { fetchBilling, fetchReceiptPdf, openBillingPortal, switchToYearly } from "../services/api";
import { Card, Chip, Head, Empty } from "./ui";
import { PLAN } from "../plan";
import { BILLING_CHANGED_EVENT, openCheckout } from "./billing";

// Settings > Billing (approved option A): the plan card, then "Paying with"
// and receipts side by side, and "Cancel subscription" at the foot. Without a
// plan yet (on the trial, or paused) the top card offers the two prices.

const day = (iso) => (iso ? new Date(iso).toLocaleDateString([], { day: "numeric", month: "long", year: "numeric" }) : "");
const shortDay = (iso) => (iso ? new Date(iso).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "");
const brand = (b) => (b ? b.charAt(0).toUpperCase() + b.slice(1).replace(/_/g, " ") : "Card");

function goTo(url) {
  window.location.assign(url);
}

function ChoosePlan({ billing, user, onError }) {
  const [busy, setBusy] = useState(null);
  const access = billing.access;
  const paused = access?.state === "paused";
  const subscribe = async (cycle) => {
    setBusy(cycle);
    onError(null);
    try {
      await openCheckout({ cycle, user });
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(null);
    }
  };
  return (
    <Card className="pad bill-top">
      <div className="f1">
        <div className="row ac wrap" style={{ gap: "calc(4 * var(--u))" }}>
          <b className="t9">Lectio</b>
          {paused ? <Chip tone="w">Trial ended</Chip> : <Chip>Free trial</Chip>}
        </div>
        <p className="sub">
          {paused
            ? `Readings and alerts are paused. Your PCs and their data are kept until ${day(access.delete_at)}.`
            : `${access?.days_left} ${access?.days_left === 1 ? "day" : "days"} left, until ${day(access?.trial_ends_at)}. No card needed until then.`}
          {" "}{billing.pcs_used} of {billing.max_pcs} PCs used.
        </p>
      </div>
      <div className="row wrap" style={{ gap: "calc(4 * var(--u))" }}>
        <button type="button" className="bk ol" onClick={() => subscribe("month")} disabled={busy !== null}>
          {busy === "month" ? "Opening…" : `Monthly · ${PLAN.monthly}`}
        </button>
        <button type="button" className="bk" onClick={() => subscribe("year")} disabled={busy !== null}>
          {busy === "year" ? "Opening…" : `Yearly · ${PLAN.yearly} (save ${PLAN.yearlySaving})`}
        </button>
      </div>
    </Card>
  );
}

function PlanCard({ billing, onError, onChanged }) {
  const [busy, setBusy] = useState(null);
  const yearly = billing.cycle === "year";
  const pastDue = billing.access?.state === "past_due";
  const run = async (what, fn) => {
    setBusy(what);
    onError(null);
    try {
      await fn();
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(null);
    }
  };
  const line = billing.cancel_at
    ? `Ends on ${day(billing.cancel_at)}; you won't be charged again`
    : pastDue
      ? "The last payment didn't go through. Paddle will try again; check your card"
      : `${billing.price} on ${day(billing.next_payment_at)}`;
  return (
    <Card className="pad bill-top">
      <div className="f1">
        <div className="row ac wrap" style={{ gap: "calc(4 * var(--u))" }}>
          <b className="t9">Lectio · {yearly ? "Yearly" : "Monthly"}</b>
          {billing.cancel_at ? <Chip tone="w">Cancelled</Chip> : pastDue ? <Chip tone="w">Payment failed</Chip> : <Chip>Active</Chip>}
        </div>
        <p className="sub">{line} · {billing.pcs_used} of {billing.max_pcs} PCs used</p>
      </div>
      <div className="row wrap" style={{ gap: "calc(4 * var(--u))" }}>
        {!yearly && !billing.cancel_at && (
          <button type="button" className="bk ol" disabled={busy !== null}
            onClick={() => run("yearly", async () => { await switchToYearly(); onChanged(); })}>
            {busy === "yearly" ? "Switching…" : `Switch to yearly · save ${PLAN.yearlySaving}`}
          </button>
        )}
        <button type="button" className="bk" disabled={busy !== null}
          onClick={() => run("manage", async () => goTo((await openBillingPortal("overview")).url))}>
          {busy === "manage" ? "Opening…" : "Manage"}
        </button>
      </div>
    </Card>
  );
}

export function BillingView({ user }) {
  const [billing, setBilling] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(null);

  const load = useCallback(() => {
    fetchBilling().then((b) => { setBilling(b); setLoadError(null); }).catch((err) => setLoadError(err.message));
  }, []);

  useEffect(() => {
    load();
    // After a checkout Paddle's webhook takes a few seconds; look again a few times.
    let timers = [];
    const again = () => { timers.forEach(clearTimeout); timers = [3000, 8000, 15000, 30000].map((ms) => setTimeout(load, ms)); };
    window.addEventListener(BILLING_CHANGED_EVENT, again);
    return () => { timers.forEach(clearTimeout); window.removeEventListener(BILLING_CHANGED_EVENT, again); };
  }, [load]);

  const portal = async (target) => {
    setBusy(target);
    setError(null);
    try {
      goTo((await openBillingPortal(target)).url);
    } catch (err) {
      setError(err.message);
      setBusy(null);
    }
  };

  const receipt = async (id) => {
    setError(null);
    const win = window.open("", "_blank"); // opened now, so the browser doesn't block it
    try {
      const { url } = await fetchReceiptPdf(id);
      if (win) win.location.href = url; else goTo(url);
    } catch (err) {
      win?.close();
      setError(err.message);
    }
  };

  if (loadError) return <Card className="pad"><p className="note w" role="alert">{loadError}</p></Card>;
  if (!billing) return <Card className="pad"><p className="sub">Loading your plan…</p></Card>;
  if (!billing.applies) {
    return (
      <Card className="pad">
        <Empty title="Nothing to pay">This account has full use of Lectio without a plan.</Empty>
      </Card>
    );
  }

  const paid = Boolean(billing.cycle);
  return (
    <div className="col" style={{ gap: "calc(8 * var(--u))" }}>
      {paid ? <PlanCard billing={billing} onError={setError} onChanged={load} /> : <ChoosePlan billing={billing} user={user} onError={setError} />}
      {error && <p className="note w" role="alert">{error}</p>}

      <div className="bill-grid">
        <Card className="pad col" style={{ gap: "calc(4 * var(--u))" }}>
          <Head icon={CreditCard} title="Paying with" />
          {billing.card ? (
            <>
              <p className="t7">{brand(billing.card.brand)} ending {billing.card.last4}</p>
              {billing.card.expiry && <p className="sub">Expires {billing.card.expiry}</p>}
            </>
          ) : (
            <p className="sub">{paid ? "Paddle has your payment details." : "No card yet. You add one when you subscribe."}</p>
          )}
          {paid && (
            <div className="mt">
              <button type="button" className="bk ol" disabled={busy !== null} onClick={() => portal("payment")}>
                {busy === "payment" ? "Opening…" : "Change card"}
              </button>
            </div>
          )}
        </Card>

        <Card className="pad col" style={{ gap: "calc(2 * var(--u))" }}>
          <Head icon={Receipt} title="Receipts" />
          {billing.receipts.length === 0 ? (
            <p className="sub">Your receipts show here after your first payment. Paddle also emails each one.</p>
          ) : (
            <ul className="bill-receipts">
              {billing.receipts.map((r) => (
                <li key={r.id}>
                  <span>{shortDay(r.billed_at)}</span>
                  <span className="sub">{r.description}</span>
                  <span>{r.currency === "USD" ? "$" : `${r.currency} `}{r.total}</span>
                  <button type="button" className="bill-pdf" onClick={() => receipt(r.id)} aria-label={`Download the receipt of ${shortDay(r.billed_at)}`}>
                    <Download strokeWidth={1.9} aria-hidden="true" /> PDF
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {paid && !billing.cancel_at && (
        <div>
          <button type="button" className="bill-cancel" disabled={busy !== null} onClick={() => portal("cancel")}>
            {busy === "cancel" ? "Opening…" : "Cancel subscription"}
          </button>
        </div>
      )}
      <p className="sub bill-foot">
        <Sparkles strokeWidth={1.9} aria-hidden="true" />
        Payments are handled by Paddle, our reseller. Prices are in US dollars; tax is added where it applies.
      </p>
    </div>
  );
}
