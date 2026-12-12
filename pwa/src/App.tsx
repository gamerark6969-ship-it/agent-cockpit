import type { ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import BottomNav from "./components/BottomNav";
import { getToken } from "./lib/api";
import Approvals from "./pages/Approvals";
import Chat from "./pages/Chat";
import Chats from "./pages/Chats";
import Connectors from "./pages/Connectors";
import Login from "./pages/Login";
import ProjectDetail from "./pages/ProjectDetail";
import Styles from "./pages/Styles";
import Projects from "./pages/Projects";
import SettingsPage from "./pages/SettingsPage";
import TaskMonitor from "./pages/TaskMonitor";
import Reminders from "./pages/Reminders";
import Automation from "./pages/Automation";

function RequireAuth({ children }: { children: ReactNode }) {
  const { pathname, search, hash } = useLocation();
  if (!getToken()) return <Navigate to="/login" replace state={{ returnTo: pathname + search + hash }} />;
  return <>{children}</>;
}

function Shell() {
  const location = useLocation();
  const hideNav = location.pathname === "/login";
  return (
    <div className={`${location.pathname === "/studio" ? "max-w-none" : "mx-auto max-w-md"} min-h-dvh bg-canvas text-fg`}>
      <div className={hideNav ? "" : "pb-nav"}>
        <Routes>
          <Route path="/styles" element={<RequireAuth><Styles /></RequireAuth>} />
          <Route path="/reminders" element={<RequireAuth><Reminders /></RequireAuth>} />
          <Route path="/login" element={<Login />} />
          <Route path="/" element={<Navigate to={{ pathname: "/studio", search: location.search, hash: location.hash }} replace />} />
          <Route
            path="/chats"
            element={
              <RequireAuth>
                <Chats />
              </RequireAuth>
            }
          />
          <Route
            path="/c/:id"
            element={
              <RequireAuth>
                <Chat />
              </RequireAuth>
            }
          />
          <Route
            path="/projects"
            element={
              <RequireAuth>
                <Projects />
              </RequireAuth>
            }
          />
          <Route
            path="/connectors"
            element={
              <RequireAuth>
                <Connectors />
              </RequireAuth>
            }
          />
          <Route
            path="/projects/:id"
            element={
              <RequireAuth>
                <ProjectDetail />
              </RequireAuth>
            }
          />
          <Route
            path="/tasks/:id"
            element={
              <RequireAuth>
                <TaskMonitor />
              </RequireAuth>
            }
          />
          <Route
            path="/approvals"
            element={
              <RequireAuth>
                <Approvals />
              </RequireAuth>
            }
          />
          <Route
            path="/studio"
            element={
              <RequireAuth>
                <Automation />
              </RequireAuth>
            }
          />
          <Route
            path="/settings"
            element={
              <RequireAuth>
                <SettingsPage />
              </RequireAuth>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </div>
      {hideNav ? null : <BottomNav />}
    </div>
  );
}

export default function App() {
  const base = (import.meta.env.BASE_URL || "/").replace(/\/$/, "") || "/";
  return (
    <BrowserRouter basename={base}>
      <Shell />
    </BrowserRouter>
  );
}
