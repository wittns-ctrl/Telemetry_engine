import React, { useMemo, useState } from "react";
import { ArrowRight, ChevronRight } from "lucide-react";
import { answersFor } from "./healthAnswers";

/**
 * The dashboard's first view (approved option B): four plain questions about
 * the PC, each answered in a sentence with a coloured dot. A problem gets a
 * button: to the alerts window (where the fixes are) when alerts are open,
 * otherwise to the tab with the details. The full readings sit behind
 * "Show advanced details".
 */
export function HealthSummary({ snapshot, security, alerts, apps, onOpenTab, onOpenAlerts, onSeeApps }) {
  const answers = useMemo(() => answersFor(snapshot, security, apps), [snapshot, security, apps]);
  const hasAlerts = alerts.length > 0;
  const [howTo, setHowTo] = useState(false);
  return (
    <section className="hs" aria-label="PC health summary">
      <ul className="card hs-list">
        {answers.map((a) => (
          <li key={a.id} className={`hs-row ${a.state}`}>
            <span className="hs-dot" aria-hidden="true" />
            <div className="hs-text">
              <b>{a.question}</b>
              <span>
                <span className="sr-only">{a.state === "warn" ? "Problem: " : a.state === "ok" ? "OK: " : "Unknown: "}</span>
                {a.text}
              </span>
              {/* Storage with the app list (approved C): the full list, and how to remove one. */}
              {a.id === "storage" && a.apps && onSeeApps && (
                <>
                  <span className="hs-actions">
                    <button type="button" className="bk" onClick={onSeeApps}>
                      See all apps <ArrowRight strokeWidth={2} aria-hidden="true" />
                    </button>
                    <button type="button" className="vd" aria-expanded={howTo} onClick={() => setHowTo((v) => !v)}>
                      How to remove an app
                    </button>
                  </span>
                  {howTo && (
                    <span className="hs-how">
                      On the PC, open Start, then Settings, Apps, Installed apps. Find the app, select the three dots next to
                      it and choose Uninstall. Lectio only shows the sizes; it never removes apps itself.
                    </span>
                  )}
                </>
              )}
            </div>
            {a.state === "warn" && !(a.id === "storage" && a.apps && onSeeApps) && (
              // "Is it safe?" goes to the Security tab, where its actions are.
              <button
                type="button"
                className="bk"
                onClick={() => (a.id === "safe" ? onOpenTab("security") : hasAlerts ? onOpenAlerts() : onOpenTab(a.tab))}
              >
                {hasAlerts || a.id === "safe" ? "See what to do" : "See details"}
              </button>
            )}
          </li>
        ))}
      </ul>
      <button type="button" className="hs-adv" onClick={() => onOpenTab("cpu")}>
        Show advanced details <ChevronRight strokeWidth={2} aria-hidden="true" />
      </button>
    </section>
  );
}
