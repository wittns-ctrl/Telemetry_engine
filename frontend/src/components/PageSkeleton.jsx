import React, { useEffect, useState } from "react";

/**
 * What shows while a page loads (approved option D): grey shapes where the
 * page's cards will appear, so nothing jumps when the data arrives, and a
 * status line saying what it's waiting for. After SLOW_MS it adds why it may
 * take a while (Render's free server sleeps when unused and takes up to a
 * minute to wake).
 */
const SLOW_MS = 10000;

export function LoadingStatus({ text }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div className="sk-status" role="status" aria-live="polite">
      <span className="sk-dot" aria-hidden="true" />
      <span>
        {text}
        {slow && (
          <span className="sk-slow">
            Taking longer than usual: Lectio&apos;s server may be waking up, which can take up to a minute.
          </span>
        )}
      </span>
    </div>
  );
}

const Bar = ({ w = "100%", h = 8 }) => <span className="sk" style={{ width: w, height: h }} />;

function SkCard({ lines = 2, tall = false, className = "" }) {
  return (
    <div className={`card sk-card ${className}`}>
      <Bar w="55%" />
      {tall ? <Bar w="40%" h={22} /> : null}
      {Array.from({ length: lines }, (_, i) => <Bar key={i} w={`${85 - i * 12}%`} />)}
    </div>
  );
}

/** Layouts: home (stat cards + summary), devices (PC list + readings), list (logs, alerts), page (anything else). */
export function PageSkeleton({ variant = "page", text = "Loading…" }) {
  let body;
  if (variant === "home") {
    body = (
      <>
        <div className="sk-row">
          <SkCard tall lines={1} /><SkCard tall lines={1} /><SkCard tall lines={1} />
        </div>
        <SkCard lines={5} />
      </>
    );
  } else if (variant === "devices") {
    body = (
      <div className="sk-row sk-split">
        <div className="sk-col sk-narrow"><SkCard lines={1} /><SkCard lines={1} /></div>
        <div className="sk-col">
          <div className="sk-row"><SkCard tall lines={0} /><SkCard tall lines={0} /><SkCard tall lines={0} /><SkCard tall lines={0} /></div>
          <SkCard lines={4} />
        </div>
      </div>
    );
  } else if (variant === "list") {
    body = (
      <div className="card sk-card">
        {Array.from({ length: 6 }, (_, i) => (
          <div key={i} className="sk-item">
            <span className="sk sk-ico" />
            <span className="sk-col f1"><Bar w={`${70 - (i % 3) * 12}%`} /><Bar w={`${45 - (i % 2) * 10}%`} h={6} /></span>
          </div>
        ))}
      </div>
    );
  } else {
    body = <><SkCard lines={3} /><SkCard lines={4} /></>;
  }
  return (
    <div className="page sk-page">
      <div className="sk-body" aria-hidden="true">{body}</div>
      <LoadingStatus text={text} />
    </div>
  );
}

/**
 * The very first moment, while Lectio checks the sign-in: the black sidebar
 * and a loading Home, instead of a blank screen.
 */
export function AppSkeleton() {
  return (
    <div className="ld-frame">
      <aside className="rail sk-rail" aria-hidden="true">
        <span className="sk sk-on-dark" style={{ width: "60%", height: 14 }} />
        {Array.from({ length: 5 }, (_, i) => <span key={i} className="sk sk-on-dark" style={{ width: "80%", height: 10 }} />)}
      </aside>
      <div className="panel">
        <PageSkeleton variant="home" text="Checking your sign-in…" />
      </div>
    </div>
  );
}
