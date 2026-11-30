import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Alert } from "./components/Alert";
import { PageLoader } from "./components/Loading";
import { LandingPage } from "./pages/LandingPage";
import { AuthPage } from "./pages/AuthPage";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { WorkspacePage } from "./pages/WorkspacePage";
import { ProfilePage } from "./pages/ProfilePage";
import { api, ApiError, errorMessage, type Account } from "./api";
import { applyStoredTheme, getStoredTheme, syncThemeFromPreferences, type ThemePreference } from "./theme";
import "./styles/global.css";
import "./styles/workspace.css";
import "./styles/profile.css";
import "./styles/theme.css";
import "./styles/loaders.css";

// Apply the remembered theme before React paints the first view.
applyStoredTheme();

type View = "loading" | "landing" | "auth" | "forgot" | "reset" | "workspace" | "profile";

function App() {
  const [account, setAccount] = useState<Account | null | undefined>();
  const [error, setError] = useState("");
  const [signingOut, setSigningOut] = useState(false);
  const [view, setView] = useState<View>("loading");
  const [themePreference, setThemePreference] = useState<ThemePreference>(() => getStoredTheme());
  const path = location.pathname;

  useEffect(() => {
    const controller = new AbortController();

    if (path === "/" || path === "") {
      api
        .account(controller.signal)
        .then((acc) => {
          syncThemeFromPreferences(acc.preferences);
          if (acc.preferences?.theme) setThemePreference(acc.preferences.theme);
          location.replace("/workspace");
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            setAccount(null);
            setView("landing");
          }
        });
      return () => controller.abort();
    }

    if (
      path === "/login" ||
      path === "/signup" ||
      path === "/forgot-password" ||
      path === "/reset-password"
    ) {
      const targetView: View =
        path === "/forgot-password"
          ? "forgot"
          : path === "/reset-password"
          ? "reset"
          : "auth";
      api
        .account(controller.signal)
        .then((acc) => {
          syncThemeFromPreferences(acc.preferences);
          if (acc.preferences?.theme) setThemePreference(acc.preferences.theme);
          location.replace("/workspace");
        })
        .catch((err) => {
          if (controller.signal.aborted) return;
          if (!(err instanceof ApiError && err.status === 401)) {
            setError(errorMessage(err));
          }
          setAccount(null);
          setView(targetView);
        });
      return () => controller.abort();
    }

    if (path === "/workspace" || path === "/profile") {
      api
        .account(controller.signal)
        .then((acc) => {
          syncThemeFromPreferences(acc.preferences);
          if (acc.preferences?.theme) setThemePreference(acc.preferences.theme);
          setAccount(acc);
          setView(path === "/profile" ? "profile" : "workspace");
        })
        .catch((err) => {
          if (controller.signal.aborted) return;
          if (err instanceof ApiError && err.status === 401) {
            location.replace("/login");
          } else {
            setError(errorMessage(err));
            setView(path === "/profile" ? "profile" : "workspace");
          }
        });
      return () => controller.abort();
    }

    location.replace("/");
  }, [path]);

  async function signOut() {
    setSigningOut(true);
    setError("");
    try {
      await api.logout();
      location.replace("/");
    } catch (err) {
      setError(errorMessage(err));
      setSigningOut(false);
    }
  }

  if (view === "landing") {
    return <LandingPage />;
  }

  if (view === "auth") {
    return <AuthPage signup={path === "/signup"} />;
  }

  if (view === "forgot") {
    return <ForgotPasswordPage />;
  }

  if (view === "reset") {
    return <ResetPasswordPage />;
  }

  return (
    <>
      {error && <Alert className="app-banner">{error}</Alert>}
      {view === "loading" && <PageLoader />}
      {view === "workspace" && account && <WorkspacePage account={account} theme={themePreference} onThemeChange={setThemePreference} signingOut={signingOut} onSignOut={signOut} onAccountUpdate={setAccount} />}
      {view === "profile" && account && <ProfilePage account={account} theme={themePreference} onThemeChange={setThemePreference} signingOut={signingOut} onSignOut={signOut} onAccountUpdate={setAccount} />}
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>
);
