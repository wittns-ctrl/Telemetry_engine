import React, { useState, useEffect, useCallback, lazy, Suspense } from 'react';
import { BrowserRouter as Router, Routes, Route, Navigate, useNavigate } from 'react-router-dom';
import { Sidebar } from './components/Sidebar';
import { MAIN_ITEMS, ALL_PAGES, PAGE_INTROS } from './components/navItems';
import { PageHeader } from './components/ui';
import './components/app.css';

// The signed-in screens (and the charts library they use) load only when opened,
// so landing-page visitors don't download the whole dashboard up front.
// After sign-in every page's code downloads quietly in the background
// (PAGE_CODE), so switching pages never waits for it.
const PAGE_CODE = [];
const named = (load, name) => {
  PAGE_CODE.push(load);
  return lazy(() => load().then((m) => ({ default: m[name] })));
};
const Dashboard = named(() => import('./components/Dashboard'), 'Dashboard');
const MetricsStudioView = named(() => import('./components/MetricsStudioView'), 'MetricsStudioView');
const LiveStreamView = named(() => import('./components/LiveStreamView'), 'LiveStreamView');
const AnalyticsView = named(() => import('./components/AnalyticsView'), 'AnalyticsView');
const SensorsView = named(() => import('./components/SensorsView'), 'SensorsView');
const HelpView = named(() => import('./components/HelpView'), 'HelpView');
const SettingsView = named(() => import('./components/SettingsView'), 'SettingsView');
const DevicesView = named(() => import('./components/DevicesView'), 'DevicesView');
const ActivityView = named(() => import('./components/ActivityView'), 'ActivityView');
const OwnerView = named(() => import('./components/OwnerView'), 'OwnerView');
import { AuthPage } from './components/AuthPage';
import { ConfirmDialog } from './components/ConfirmDialog';
import { AlertPopup } from './components/AlertPopup';
import { AlertsModal } from './components/AlertsModal';
import { onFeed } from './services/feed';
import { ConnectionStrip } from './components/ConnectionStrip';
import { UpdateNotice } from './components/UpdateNotice';
import { BillingBanner } from './components/BillingBanner';
import { BILLING_CHANGED_EVENT, setAccountPaused } from './components/billing';
import { LogOut, PenLine } from 'lucide-react';
import ForgotPassword from './pages/ForgotPassword';
import ResetPassword from './pages/ResetPassword';
import VerifyEmail from './pages/VerifyEmail';
import Landing from './pages/Landing';
import { PrivacyPage, TermsPage, RefundPage } from './pages/Legal';

import {
  fetchUnreadAlertCount,
  ALERTS_CHANGED_EVENT,
  fetchCurrentUser,
  logoutUser,
  getAccessToken,
  hasSavedSession,
  restoreSession,
  AUTH_LOGOUT_EVENT,
} from './services/api';
import { AppSkeleton, PageSkeleton } from './components/PageSkeleton';

// The alert a notification linked to, kept for this tab until it's shown, so
// signing in first doesn't lose it. The address bar is tidied straight away.
const LINKED_ALERT_KEY = 'lectio_linked_alert';
function takeLinkedAlert() {
  try {
    const params = new URLSearchParams(window.location.search);
    // A daily-check notification links to /?report=<id>; the report card picks it up.
    const report = params.get('report');
    if (report && /^[a-f0-9]{24}$/.test(report)) {
      sessionStorage.setItem('lectio_linked_report', report);
      params.delete('report');
      const rest0 = params.toString();
      window.history.replaceState(null, '', window.location.pathname + (rest0 ? `?${rest0}` : '') + window.location.hash);
    }
    const id = params.get('alert');
    if (id && /^[a-f0-9]{24}$/.test(id)) {
      sessionStorage.setItem(LINKED_ALERT_KEY, id);
      params.delete('alert');
      const rest = params.toString();
      window.history.replaceState(null, '', window.location.pathname + (rest ? `?${rest}` : '') + window.location.hash);
    }
    // Kept until the alert is opened: signing in with Google reloads the page.
    const saved = sessionStorage.getItem(LINKED_ALERT_KEY);
    return saved && /^[a-f0-9]{24}$/.test(saved) ? saved : null;
  } catch {
    return null;
  }
}

function App() {
  const navigate = useNavigate();
  const [user, setUser] = useState(null);
  // Account settings changed on another open page: show them here too.
  useEffect(() => onFeed((msg) => {
    if (msg.type === 'user' && msg.user) setUser((prev) => (prev ? { ...prev, ...msg.user } : prev));
  }), []);
  const [isAuthenticated, setIsAuthenticated] = useState(() => Boolean(getAccessToken()));
  // The access token isn't stored, so a page load first trades the refresh
  // cookie for one. Until that answers, show nothing rather than flash the
  // public landing page at someone who is signed in.
  const [sessionChecked, setSessionChecked] = useState(() => Boolean(getAccessToken()) || !hasSavedSession());
  const [isLogoutOpen, setIsLogoutOpen] = useState(false);

  // Which signed-in page is open, and the Dashboard's tab (the alert pop-up opens "Alerts").
  const [activeNav, setActiveNav] = useState('dashboard');
  const [dashboardTab, setDashboardTab] = useState('summary');

  // Settings reports unsaved edits here, so leaving the page asks first.
  const [settingsDirty, setSettingsDirty] = useState(false);
  const [pendingNav, setPendingNav] = useState(null);
  const [alertsOpen, setAlertsOpen] = useState(false);  // the alerts window (bell, menu, pop-up)
  // An alert to open straight away: the PC's notification links to /?alert=<id>.
  const [linkedAlert, setLinkedAlert] = useState(() => takeLinkedAlert());
  // "Fix" on any alert: the alerts window straight at that alert's fixes and diagnosis.
  const openAlert = useCallback((id) => {
    setAlertsOpen(false);
    setLinkedAlert(id);
    setTimeout(() => setAlertsOpen(true), 0);
  }, []);
  useEffect(() => {
    if (!isAuthenticated || !linkedAlert) return;
    try { sessionStorage.removeItem(LINKED_ALERT_KEY); } catch { /* storage blocked */ }
    setAlertsOpen(true);
  }, [isAuthenticated, linkedAlert]);
  const goTo = useCallback((id) => {
    // "Alerts" isn't a page: it opens the alerts window over the current one.
    if (id === 'alerts') {
      setAlertsOpen(true);
      return;
    }
    if (settingsDirty && activeNav === 'settings' && id !== 'settings') {
      setPendingNav(id);
      return;
    }
    setActiveNav(id);
  }, [settingsDirty, activeNav]);

  // Sidebar mode: every page load opens the full sidebar; the toggle slims it
  // down to the icon rail for the rest of the visit.
  const [sidebarExpanded, setSidebarExpanded] = useState(true);
  const toggleSidebar = useCallback(() => setSidebarExpanded((prev) => !prev), []);

  // Signed in: fetch the other pages' code while the first one shows.
  useEffect(() => {
    if (!isAuthenticated) return undefined;
    const timer = setTimeout(() => PAGE_CODE.forEach((load) => load().catch(() => {})), 1500);
    return () => clearTimeout(timer);
  }, [isAuthenticated]);

  // Unread alerts across all the user's PCs, for the bell in the header. New
  // alerts and "Mark all as read" (on any open page) update it at once.
  const [openAlerts, setOpenAlerts] = useState(0);
  useEffect(() => {
    if (!isAuthenticated) return undefined;
    let cancelled = false;
    const load = () => fetchUnreadAlertCount()
      .then((n) => { if (!cancelled) setOpenAlerts(n); })
      .catch(() => {});
    load();
    const timer = setInterval(load, 30000);
    window.addEventListener(ALERTS_CHANGED_EVENT, load);
    const stop = onFeed((msg) => { if (msg.type === 'alerts' || msg.type === 'alerts_read') load(); });
    return () => { cancelled = true; clearInterval(timer); stop(); window.removeEventListener(ALERTS_CHANGED_EVENT, load); };
  }, [isAuthenticated, activeNav]);

  // Load initial metadata
  const loadInitialData = useCallback(async () => {
    if (!(await restoreSession())) {
      setIsAuthenticated(false);
      setSessionChecked(true);
      return;
    }
    try {
      const currentUser = await fetchCurrentUser().catch(() => null);
      if (currentUser) {
        setUser(currentUser);
        setIsAuthenticated(true);
      } else if (!getAccessToken()) {
        // Token was rejected and could not be refreshed.
        setUser(null);
        setIsAuthenticated(false);
      }
    } catch (err) {
      console.error('Error loading the signed-in user:', err);
    } finally {
      setSessionChecked(true);
    }
  }, []);

  useEffect(() => {
    loadInitialData();
  }, [loadInitialData]);

  // api.js fires this when a refresh fails and the session is cleared.
  useEffect(() => {
    const onLoggedOut = () => {
      setUser(null);
      setIsAuthenticated(false);
    };
    window.addEventListener(AUTH_LOGOUT_EVENT, onLoggedOut);
    return () => window.removeEventListener(AUTH_LOGOUT_EVENT, onLoggedOut);
  }, []);

  const handleAuthSuccess = useCallback(() => {
    setIsAuthenticated(true);
    loadInitialData();
    navigate("/");
  }, [loadInitialData, navigate]);

  const handleConfirmSignOut = async () => {
    await logoutUser();
    setUser(null);
    setIsAuthenticated(false);
    setIsLogoutOpen(false);
    setSettingsDirty(false);
    navigate("/signin");
  };

  // Settings > Billing, from the trial card, the paused banner and the PC pages.
  const [settingsTab, setSettingsTab] = useState(null);
  const openBilling = useCallback(() => { setSettingsTab({ tab: 'billing', at: Date.now() }); goTo('settings'); }, [goTo]);

  // The PC pages say "paused by the trial" rather than "stopped reporting".
  setAccountPaused(user?.billing?.state === 'paused');

  // After a checkout, Paddle's webhook takes a few seconds: refresh the account until the plan shows.
  useEffect(() => {
    let timers = [];
    const refresh = () => {
      timers.forEach(clearTimeout);
      timers = [2000, 5000, 10000, 20000, 40000].map((ms) => setTimeout(() => {
        fetchCurrentUser().then((u) => { if (u) setUser(u); }).catch(() => {});
      }, ms));
    };
    window.addEventListener(BILLING_CHANGED_EVENT, refresh);
    return () => { timers.forEach(clearTimeout); window.removeEventListener(BILLING_CHANGED_EVENT, refresh); };
  }, []);

  const activeItem = ALL_PAGES.find((item) => item.id === activeNav) || MAIN_ITEMS[0];

  // Checking the sign-in: the app's outline instead of a blank screen.
  if (!sessionChecked) return <AppSkeleton />;

  // Show full-page auth routes
  return (
    <Routes>
      <Route path="/signin" element={isAuthenticated ? <Navigate to="/" replace /> : <AuthPage onAuthSuccess={handleAuthSuccess} />} />
      <Route path="/signup" element={isAuthenticated ? <Navigate to="/" replace /> : <AuthPage key="signup" initialScreen="signup" onAuthSuccess={handleAuthSuccess} />} />
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="/reset-password" element={<ResetPassword />} />
      <Route path="/verify-email" element={<VerifyEmail />} />
      <Route path="/privacy" element={<PrivacyPage />} />
      <Route path="/terms" element={<TermsPage />} />
      <Route path="/refunds" element={<RefundPage />} />
      <Route path="/" element={!isAuthenticated ? <Landing /> : (
        <div className="ld-frame">
          <Sidebar
            activeNav={activeNav}
            setActiveNav={goTo}
            onLogout={() => setIsLogoutOpen(true)}
            user={user}
            expanded={sidebarExpanded}
            onToggle={toggleSidebar}
            alertsCount={openAlerts}
            onSubscribe={openBilling}
          />

          <div className="panel">
            <PageHeader
              title={activeItem.label}
              intro={PAGE_INTROS[activeNav]}
              alertsCount={openAlerts}
              onNavigate={goTo}
              onBell={() => setAlertsOpen(true)}
              onDashboardTab={(tab) => { setDashboardTab(tab); goTo('dashboard'); }}
            />

            <ConnectionStrip />
            <UpdateNotice />
            <BillingBanner billing={user?.billing} onSubscribe={openBilling} />
            <main className="page" aria-label={activeItem.label}>
              <Suspense fallback={<PageSkeleton text="Opening the page…" />}>
                {activeNav === 'dashboard' && <Dashboard onNavigate={goTo} tab={dashboardTab} onTabChange={setDashboardTab} />}

                {activeNav === 'devices' && <DevicesView onOpenAlerts={() => setAlertsOpen(true)} onOpenAlert={openAlert} />}

                {activeNav === 'activity' && <ActivityView />}

                {activeNav === 'metrics' && <MetricsStudioView onNavigate={goTo} />}

                {activeNav === 'live' && <LiveStreamView onNavigate={goTo} />}

                {activeNav === 'analytics' && <AnalyticsView onNavigate={goTo} />}

                {activeNav === 'sensors' && <SensorsView onNavigate={goTo} />}

                {activeNav === 'help' && <HelpView onNavigate={goTo} />}

                {activeNav === 'owner' && user?.is_owner && <OwnerView />}

                {activeNav === 'settings' && (
                  <SettingsView
                    user={user}
                    onUserUpdated={setUser}
                    onSignedOut={handleConfirmSignOut}
                    onDirtyChange={setSettingsDirty}
                    openTab={settingsTab}
                  />
                )}
              </Suspense>
            </main>
          </div>


          <AlertPopup onSeeAll={() => setAlertsOpen(true)} onFix={openAlert} paused={alertsOpen} />

          {alertsOpen && (
            <AlertsModal
              initialAlertId={linkedAlert}
              onClose={() => { setAlertsOpen(false); setLinkedAlert(null); }}
              onOpenLogs={() => { setAlertsOpen(false); setLinkedAlert(null); goTo('activity'); }}
            />
          )}

          <ConfirmDialog
            open={isLogoutOpen}
            icon={LogOut}
            title="Sign out of Lectio?"
            confirmLabel="Sign out"
            busyLabel="Signing out…"
            onConfirm={handleConfirmSignOut}
            onCancel={() => setIsLogoutOpen(false)}
          >
            <p>Your PCs keep sending readings while you&apos;re away. Sign in again to see them.</p>
          </ConfirmDialog>

          <ConfirmDialog
            open={pendingNav !== null}
            icon={PenLine}
            title="Leave without saving?"
            confirmLabel="Leave page"
            cancelLabel="Keep editing"
            onConfirm={() => {
              setSettingsDirty(false);
              setActiveNav(pendingNav);
              setPendingNav(null);
            }}
            onCancel={() => setPendingNav(null)}
          >
            <p>You changed your name in Settings but didn&apos;t save it. If you leave now, the change is lost.</p>
          </ConfirmDialog>

        </div>
      )} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}


function AppWrapper() {
  return (
    <Router>
      <App />
    </Router>
  );
}

export default AppWrapper;
