import React from "react";
import { CreditCard, PauseCircle } from "lucide-react";
import { PLAN } from "../plan";

const day = (iso) => (iso ? new Date(iso).toLocaleDateString([], { day: "numeric", month: "long" }) : "");

/**
 * Above every page when the account is paused (approved option A: a rose
 * banner; the PC pages grey their readings as "Paused"), or when the last
 * payment failed.
 */
export function BillingBanner({ billing, onSubscribe }) {
  if (billing?.state === "paused") {
    return (
      <div className="bill-banner" role="status">
        <span className="row ac" style={{ gap: 8 }}>
          <PauseCircle strokeWidth={1.9} aria-hidden="true" style={{ width: 18, height: 18, flex: "none" }} />
          <span><b>Your free trial has ended.</b> Readings and alerts are paused. Your data is kept until {day(billing.delete_at)}.</span>
        </span>
        <button type="button" className="bk" onClick={onSubscribe}>Subscribe · {PLAN.monthly}/month</button>
      </div>
    );
  }
  if (billing?.state === "past_due") {
    return (
      <div className="bill-banner" role="status">
        <span className="row ac" style={{ gap: 8 }}>
          <CreditCard strokeWidth={1.9} aria-hidden="true" style={{ width: 18, height: 18, flex: "none" }} />
          <span><b>Your last payment didn&apos;t go through.</b> Lectio keeps working while Paddle tries again. Check your card.</span>
        </span>
        <button type="button" className="bk" onClick={onSubscribe}>Open Billing</button>
      </div>
    );
  }
  return null;
}
