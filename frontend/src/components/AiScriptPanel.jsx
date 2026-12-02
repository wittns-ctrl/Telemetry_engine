import React, { useEffect, useState } from "react";
import { Play, Sparkles } from "lucide-react";
import { requestAiScript, runAiScript } from "../services/api";
import { onFeed } from "../services/feed";
import { EnableAiScripts, EnableFixes } from "./fixes";
import { useLiveFixLevel } from "./fixState";

/**
 * Solve with AI (approved design A): inside the alert, below the usual fixes.
 * Lectio AI writes a short script; you see its plain steps, can unfold the
 * exact script, and send it to the PC, where someone must read it and click
 * Allow. Nothing runs from here without that.
 */
export function AiScriptPanel({ device, alert }) {
  const [state, setState] = useState({ step: "idle" }); // idle, writing, ready, sending, sent, error
  const [showScript, setShowScript] = useState(false);
  // The two switches that allow running, kept current when they change on
  // any open page (Settings, My PCs, or the buttons below).
  const liveLevel = useLiveFixLevel();
  const [livePcOn, setLivePcOn] = useState(null);
  useEffect(() => onFeed((msg) => {
    if (msg.type === "device" && msg.device?.id === device.id) setLivePcOn(Boolean(msg.device.ai_scripts_enabled));
  }), [device.id]);

  const write = async () => {
    setState({ step: "writing" });
    setShowScript(false);
    try {
      setState({ step: "ready", script: await requestAiScript(device.id, alert.id) });
    } catch (err) {
      setState({ step: "error", text: err.message });
    }
  };

  const run = async () => {
    const script = state.script;
    setState({ step: "sending", script });
    try {
      await runAiScript(script.id);
      setState({ step: "sent", script });
    } catch (err) {
      setState({ step: "ready", script, runError: err.message });
    }
  };

  if (state.step === "idle" || state.step === "error") {
    return (
      <div className="ais">
        <button type="button" className="ais-ask" onClick={write}>
          <Sparkles strokeWidth={2} aria-hidden="true" />Solve with AI
        </button>
        {state.step === "error" && <p className="note w" role="alert">{state.text}</p>}
      </div>
    );
  }
  if (state.step === "writing") {
    return <p className="sub ais" role="status">Lectio AI is writing a script for this…</p>;
  }

  const s = state.script;
  const scriptId = `ais-code-${s.id}`;
  // Why it can't run: the account only suggests fixes, or AI scripts are off
  // for this PC. The server checks both again when it's sent.
  const suggestOnly = liveLevel ? liveLevel === "suggest" : Boolean(s.why_not?.startsWith("Your account only suggests"));
  const pcOn = livePcOn ?? Boolean(device.ai_scripts_enabled);
  const canRun = !suggestOnly && pcOn;
  return (
    <div className="ais">
      <p className="ais-by"><Sparkles strokeWidth={2} aria-hidden="true" />Lectio AI suggests</p>
      <p className="txt ais-sum">{s.summary}</p>
      {s.steps.length > 0 && <ol className="ais-steps">{s.steps.map((t, i) => <li key={i}>{t}</li>)}</ol>}
      <button type="button" className="ais-show" aria-expanded={showScript} aria-controls={scriptId}
        onClick={() => setShowScript((v) => !v)}>
        {showScript ? "Hide the script" : `Show the script (${s.lines} line${s.lines === 1 ? "" : "s"})`}
      </button>
      {showScript && <pre id={scriptId} className="ais-code"><code>{s.script}</code></pre>}

      {state.step === "sent" ? (
        <p className="ap-sent" role="status">Sent to {device.device_name}. Someone there must read the script and click Yes before it runs. You can follow it on My Devices.</p>
      ) : (
        <div className="row ac wrap ais-go">
          <button type="button" className="ais-run" onClick={run} disabled={!canRun || state.step === "sending"}>
            <Play strokeWidth={2.2} aria-hidden="true" />
            {state.step === "sending" ? "Sending…" : `Run on ${device.device_name}`}
          </button>
          {s.closes ? <span className="ais-chip high">Closes {s.closes}</span>
            : s.empties_recycle_bin ? <span className="ais-chip high">Empties the Recycle Bin</span>
            : <span className={s.risk === "low" ? "ais-chip low" : "ais-chip mid"}>{s.risk === "low" ? "Only looks, changes nothing" : "Changes settings"}</span>}
        </div>
      )}
      {state.step !== "sent" && (s.closes || s.empties_recycle_bin) && (
        <p className="note w" role="note">
          {s.closes && <>This closes <b>{s.closes}</b> on {device.device_name}: anything unsaved in it is lost. </>}
          {s.empties_recycle_bin && <>This empties the Recycle Bin for good. </>}
          The person at the PC is warned before they click Yes.
        </p>
      )}
      {state.step !== "sent" && suggestOnly && (
        <div className="note col" role="note" style={{ gap: "calc(4 * var(--u))" }}>
          <span>Run is off because your account is set to <b>Only suggest</b>: Lectio never changes your PCs on its own.</span>
          <div><EnableFixes /></div>
        </div>
      )}
      {state.step !== "sent" && !suggestOnly && !pcOn && (
        <div className="note col" role="note" style={{ gap: "calc(4 * var(--u))" }}>
          <span>Run is off because Lectio AI scripts are switched off for {device.device_name}.</span>
          <div><EnableAiScripts device={device} /></div>
        </div>
      )}
      {state.runError && <p className="note w" role="alert">{state.runError}</p>}
    </div>
  );
}
