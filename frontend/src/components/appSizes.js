// Shared words and numbers for "Apps using the most space" (approved A + C).

/** 97.4 GB, 850 MB, or null when the app doesn't tell Windows its size. */
export function fmtSize(mb) {
  if (mb === null || mb === undefined) return null;
  if (mb >= 1024) return `${(mb / 1024).toFixed(mb >= 100 * 1024 ? 0 : 1)} GB`;
  return `${Math.max(1, Math.round(mb))} MB`;
}

/** "Mar 2025" from "2025-03-14"; "—" when Windows doesn't know. */
export function fmtInstalled(day) {
  if (!day) return "—";
  const d = new Date(`${day}T12:00:00`);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleDateString("en-US", { month: "short", year: "numeric" });
}

/** "today at 08:14", "yesterday at 21:02", "on 3 Dec at 10:00". */
export function fmtChecked(iso, now = new Date()) {
  if (!iso) return "";
  const d = new Date(iso);
  const time = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 86400000);
  if (diff === 0) return `today at ${time}`;
  if (diff === 1) return `yesterday at ${time}`;
  return `on ${d.toLocaleDateString("en-GB", { day: "numeric", month: "short" })} at ${time}`;
}

/** The biggest apps with a known size, biggest first. */
export function biggest(apps, n = 3) {
  return (apps || []).filter((a) => a.size_mb != null).sort((a, b) => b.size_mb - a.size_mb).slice(0, n);
}

/** "97 GB": a rounded size for sentences. */
export function shortSize(mb) {
  return mb >= 1024 ? `${Math.round(mb / 1024)} GB` : `${Math.max(1, Math.round(mb))} MB`;
}

/** "Flight Simulator (97 GB)". */
export function named(app) {
  return `${app.name} (${shortSize(app.size_mb)})`;
}
