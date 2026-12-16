import { fetchBillingConfig } from "../services/api";

// Paddle checkout (Paddle.js v2, loaded only when someone subscribes) and the
// "account paused" flag the PC pages read (pcState.js).

export const BILLING_CHANGED_EVENT = "lectio:billing-changed";
const PADDLE_JS = "https://cdn.paddle.com/paddle/v2/paddle.js";

let configPromise = null;
let paddlePromise = null;
let checkoutDone = null; // called once Paddle says the payment went through

/** GET /billing/config, asked once per page load. */
export function billingConfig() {
  if (!configPromise) {
    configPromise = fetchBillingConfig().catch((err) => {
      configPromise = null;
      throw err;
    });
  }
  return configPromise;
}

function loadPaddle(config) {
  if (paddlePromise) return paddlePromise;
  paddlePromise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = PADDLE_JS;
    script.async = true;
    script.onload = () => {
      const Paddle = window.Paddle;
      if (!Paddle) {
        reject(new Error("Couldn't start Paddle's checkout. Try again."));
        return;
      }
      if (config.environment === "sandbox") Paddle.Environment.set("sandbox");
      Paddle.Initialize({
        token: config.client_token,
        eventCallback: (event) => {
          if (event?.name === "checkout.completed") {
            const done = checkoutDone;
            checkoutDone = null;
            done?.();
            window.dispatchEvent(new Event(BILLING_CHANGED_EVENT));
          }
        },
      });
      resolve(Paddle);
    };
    script.onerror = () => {
      paddlePromise = null;
      script.remove();
      reject(new Error("Couldn't load Paddle's checkout. Check your connection and try again."));
    };
    document.head.appendChild(script);
  });
  return paddlePromise;
}

/**
 * Open Paddle's checkout over the page for the monthly or yearly price.
 * The account id travels as custom data, so Paddle's webhook finds the account.
 */
export async function openCheckout({ cycle, user, onDone }) {
  const config = await billingConfig();
  const price = cycle === "year" ? config.yearly : config.monthly;
  if (!config.enabled || !config.client_token || !price?.id) {
    throw new Error("Payments aren't open yet. Try again later.");
  }
  const Paddle = await loadPaddle(config);
  checkoutDone = onDone || null;
  Paddle.Checkout.open({
    items: [{ priceId: price.id, quantity: 1 }],
    customer: user?.email ? { email: user.email } : undefined,
    customData: { user_id: user?.id },
    settings: { displayMode: "overlay", theme: "light", allowLogout: false },
  });
}

// Whether the signed-in account is paused (trial over, no plan). Set by App.
let accountPaused = false;
export const setAccountPaused = (value) => { accountPaused = Boolean(value); };
export const isAccountPaused = () => accountPaused;
