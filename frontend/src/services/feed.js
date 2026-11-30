// Changes the server pushes to every open page of the account, over the
// account feed socket (AlertPopup owns it; app/services/account_events.py
// lists the messages). Any view can listen without opening its own socket.
const EVENT = "lectio:feed";

export function emitFeed(message) {
  window.dispatchEvent(new CustomEvent(EVENT, { detail: message }));
}

/** Call handler(message) for each pushed change; returns the unsubscribe function. */
export function onFeed(handler) {
  const listener = (e) => handler(e.detail);
  window.addEventListener(EVENT, listener);
  return () => window.removeEventListener(EVENT, listener);
}
