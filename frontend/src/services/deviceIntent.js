// "See all apps" on Home opens My PCs at that PC's Storage tab. The page
// reads the request when it opens (peek, safe to call twice in StrictMode)
// and clears it once it has opened (clear).

let pending = null;

export function openDeviceAt(id, view) {
  pending = { id, view };
}

export function peekDeviceIntent() {
  return pending;
}

export function clearDeviceIntent() {
  pending = null;
}
