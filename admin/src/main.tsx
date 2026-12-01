import { StrictMode, Suspense, lazy, useMemo } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation, useNavigate } from "react-router";
import { App as AntApp, ConfigProvider, Layout, Menu, theme } from "antd";
import { Authenticated, Refine, useGetIdentity, useLogout, useMenu } from "@refinedev/core";
import routerProvider, { NavigateToResource } from "@refinedev/react-router";
import { DashboardOutlined, FileSearchOutlined, RobotOutlined, SettingOutlined, TeamOutlined } from "@ant-design/icons";
import { Activity, Layers3, LogOut, Shield, Sparkles } from "lucide-react";
import "antd/dist/reset.css";
import "@ant-design/v5-patch-for-react-19";
import { DashboardPage } from "./pages/Dashboard";
import { LoginPage } from "./pages/Login";
import { authProvider } from "./providers/auth";
import { dataProvider } from "./providers/data";
import "./styles.css";

const AuditLogPage = lazy(() => import("./pages/AuditLog").then((module) => ({ default: module.AuditLogPage })));
const PersonasPage = lazy(() => import("./pages/Personas").then((module) => ({ default: module.PersonasPage })));
const SettingsPage = lazy(() => import("./pages/Settings").then((module) => ({ default: module.SettingsPage })));
const UsersPage = lazy(() => import("./pages/Users").then((module) => ({ default: module.UsersPage })));

interface Identity { id: string; name: string; email: string; role: string }

function PortalLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { mutate: logout } = useLogout();
  const { data: identity } = useGetIdentity<Identity>();
  const { menuItems } = useMenu();
  const active = location.pathname.includes("/users") ? "users" : location.pathname.includes("/personas") ? "personas" : location.pathname.includes("/audit") ? "audit" : location.pathname.includes("/settings") ? "settings" : "overview";
  const title = active === "users" ? "Users" : active === "personas" ? "Personas" : active === "audit" ? "Audit log" : active === "settings" ? "Settings" : "Overview";
  const iconFor = (name: string | undefined) => name === "users" ? <TeamOutlined /> : name === "personas" ? <RobotOutlined /> : name === "audit" ? <FileSearchOutlined /> : name === "settings" ? <SettingOutlined /> : <DashboardOutlined />;
  const items = menuItems.filter((item) => ["overview", "users", "personas", "audit", "settings"].includes(item.name)).map((item) => ({
    key: item.name,
    icon: iconFor(item.name),
    label: item.label,
  }));
  const initials = (identity?.name || identity?.email || "AD").split(/[\s@._-]+/).filter(Boolean).slice(0, 2).map((part) => part[0]).join("").toUpperCase();

  return <Layout className="admin-layout">
    <aside className="side-nav">
      <div className="sidebar-brand"><div className="brand-mark"><Sparkles size={19} /></div><div><div className="brand-name">RAG <span>ADMIN</span></div><div className="brand-caption">CONTROL CENTER</div></div></div>
      <div className="nav-label">WORKSPACE</div>
      <Menu mode="inline" selectedKeys={[active]} items={items} onClick={({ key }) => navigate(key === "overview" ? "/admin" : `/admin/${key}`)} className="admin-menu" />
      <div className="sidebar-spacer" />
      <div className="sidebar-status"><div className="status-header"><span className="status-dot" /> ALL SYSTEMS NOMINAL</div><div className="status-copy">Your platform is running normally.</div><div className="status-footer"><span><Activity size={12} /> LIVE</span><span>v0.1</span></div></div>
      <button className="profile-chip" onClick={() => logout()}><div className="profile-avatar">{initials || "AD"}</div><div className="profile-text"><strong>{identity?.name || "Administrator"}</strong><span>{identity?.role || "admin"} · {identity?.email || ""}</span></div><LogOut size={15} className="profile-logout" /></button>
    </aside>
    <Layout className="content-layout">
      <header className="topbar"><div className="breadcrumbs"><span>ADMIN</span><i>/</i><strong>{title.toUpperCase()}</strong></div><div className="topbar-right"><span className="topbar-environment"><span className="status-dot" /> PRODUCTION</span><div className="topbar-divider" /><div className="topbar-lock"><Shield size={14} /><span>Secure session</span></div><div className="small-avatar">{initials || "AD"}</div></div></header>
      <main className="main-content"><Suspense fallback={<div className="route-loader"><span className="loading-mark"><Sparkles size={18} /></span></div>}><Outlet /></Suspense></main>
      <footer className="page-footer"><span><Layers3 size={13} /> RAG PLATFORM ADMIN</span><span>INTERNAL USE ONLY <i>·</i> {new Date().getFullYear()}</span></footer>
    </Layout>
  </Layout>;
}

function LoginRedirect() {
  const { data, isLoading } = useGetIdentity<Identity>();
  if (isLoading) return <div className="route-loader"><span className="loading-mark"><Sparkles size={18} /></span></div>;
  return <Navigate to={data ? "/admin" : "/admin/login"} replace />;
}

function App() {
  const router = useMemo(() => routerProvider, []);
  return <ConfigProvider theme={{ algorithm: theme.defaultAlgorithm, token: { colorPrimary: "#1c6b55", colorText: "#1d2925", colorBorder: "#e4e9e6", borderRadius: 8, fontFamily: "'DM Sans', Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif", controlHeight: 40 }, components: { Menu: { itemSelectedBg: "#eaf3ef", itemSelectedColor: "#175b48", itemHoverBg: "#f4f7f5" }, Table: { headerBg: "#f7f9f7", headerColor: "#77827d", borderColor: "#e9eeeb" }, Button: { primaryShadow: "none" } } }}>
    <AntApp>
      <Refine routerProvider={router} authProvider={authProvider} dataProvider={dataProvider} resources={[
        { name: "overview", list: "/admin", meta: { label: "Overview", icon: <DashboardOutlined /> } },
        { name: "users", list: "/admin/users", meta: { label: "Users", icon: <TeamOutlined /> } },
        { name: "personas", list: "/admin/personas", create: "/admin/personas/create", edit: "/admin/personas/edit/:id", meta: { label: "Personas", icon: <RobotOutlined /> } },
        { name: "audit", list: "/admin/audit", meta: { label: "Audit log", icon: <FileSearchOutlined /> } },
        { name: "settings", list: "/admin/settings", meta: { label: "Settings", icon: <SettingOutlined /> } },
      ]} options={{ syncWithLocation: true, warnWhenUnsavedChanges: true, disableTelemetry: true, projectId: "rag-admin" }}>
        <Routes>
          <Route path="/admin/login" element={<LoginPage />} />
          <Route path="/admin" element={<Authenticated key="admin-auth" fallback={<Navigate to="/admin/login" replace />}><PortalLayout /></Authenticated>}>
            <Route index element={<DashboardPage />} />
            <Route path="users" element={<UsersPage />} />
            <Route path="personas" element={<PersonasPage />} />
            <Route path="audit" element={<AuditLogPage />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<NavigateToResource resource="overview" />} />
          </Route>
          <Route path="*" element={<LoginRedirect />} />
        </Routes>
      </Refine>
    </AntApp>
  </ConfigProvider>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><BrowserRouter><App /></BrowserRouter></StrictMode>);
