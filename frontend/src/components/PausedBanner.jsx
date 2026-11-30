import React from "react";
import { CloudUpload, PauseCircle } from "lucide-react";

/** Option A's dark banner above the readings. */
export function PausedBanner({ state }) {
  if (!state?.paused && !state?.catchingUp) return null;
  const Icon = state.catchingUp ? CloudUpload : PauseCircle;
  return (
    <div className={state.catchingUp ? "pc-paused catch" : "pc-paused"} role="status">
      <Icon strokeWidth={1.9} aria-hidden="true" />
      <span className="f1">
        <b>{state.title}</b>
        <span>{state.text}</span>
      </span>
    </div>
  );
}
