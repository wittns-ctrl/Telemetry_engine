import React from "react";
import { PauseCircle } from "lucide-react";

/** Option A's dark banner above the readings. */
export function PausedBanner({ state }) {
  if (!state?.paused) return null;
  return (
    <div className="pc-paused" role="status">
      <PauseCircle strokeWidth={1.9} aria-hidden="true" />
      <span className="f1">
        <b>{state.title}</b>
        <span>{state.text}</span>
      </span>
    </div>
  );
}
