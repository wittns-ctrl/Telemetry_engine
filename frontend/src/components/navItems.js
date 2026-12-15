import { House, Monitor, Bell, ScrollText, LifeBuoy, Radio, ChartSpline, Server, Database, Settings, Users } from "lucide-react";

// The sidebar, kept short for people who aren't technical: four everyday
// items, the expert tools folded under "Advanced", and Settings. Ids must
// match the views rendered in App.jsx; "alerts" opens the alerts window
// instead of a page.
export const MAIN_ITEMS = [
  { id: "dashboard", label: "Home", icon: House },
  { id: "devices", label: "My PCs", icon: Monitor },
  { id: "alerts", label: "Alerts", icon: Bell },
  { id: "help", label: "Help", icon: LifeBuoy },
];

export const ADVANCED_ITEMS = [
  { id: "live", label: "Live Monitor", icon: Radio },
  { id: "analytics", label: "Analytics", icon: ChartSpline },
  { id: "sensors", label: "Sensors", icon: Server },
  { id: "metrics", label: "Metrics Studio", icon: Database },
  { id: "activity", label: "Logs", icon: ScrollText },
];

export const OTHER_ITEMS = [
  { id: "settings", label: "Settings", icon: Settings },
];

// Shown only to accounts the API marks is_owner (OWNER_EMAILS).
export const OWNER_ITEM = { id: "owner", label: "Owner", icon: Users };

export const ALL_PAGES = [...MAIN_ITEMS, ...ADVANCED_ITEMS, OWNER_ITEM, ...OTHER_ITEMS].filter((i) => i.id !== "alerts");

// One line under each page's title, saying what the page is for.
export const PAGE_INTROS = {
  activity: "Every alert, fix and sign-in on your account and PCs. The last 7 days in full, older days zipped.",
  live: "Every reading as your PC sends it, for watching things in real time.",
  analytics: "How your readings have changed over days and weeks.",
  sensors: "Each sensor Lectio reads on your PCs, with its latest value.",
  metrics: "The raw readings stored for your PCs, for experts and developers.",
  owner: "Everyone's accounts and who's using Lectio. Only you see this page; their PCs' readings stay private.",
};
