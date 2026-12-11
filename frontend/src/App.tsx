import React, { useEffect, useState } from "react";
import { apiFetch, MeResponse, UserProfile } from "./services/api";
import { NavTab, PlatformLayout } from "./layouts/PlatformLayout";
import { LoginPage } from "./pages/LoginPage";
import { ChatPage } from "./pages/ChatPage";
import { ApiDashboardPage } from "./pages/ApiDashboardPage";
import { SettingsPage } from "./pages/SettingsPage";
import { AdminPage } from "./pages/AdminPage";

export const App: React.FC = () => {
  const [me, setMe] = useState<MeResponse | null>(null);
  const [checking, setChecking] = useState(true);
  const [activeTab, setActiveTab] = useState<NavTab>("chat");
  const [clusterStatus, setClusterStatus] = useState("OFFLINE");

  const fetchMe = async () => {
    try {
      const data = await apiFetch<MeResponse>("/api/auth/me");
      setMe(data);
    } catch {
      setMe(null);
    } finally {
      setChecking(false);
    }
  };

  useEffect(() => {
    fetchMe();
  }, []);

  useEffect(() => {
    if (!me) return;
    const poll = async () => {
      try {
        const res = await apiFetch<{ cluster_status: string }>(
          "/api/workers/status"
        );
        setClusterStatus(res.cluster_status || "OFFLINE");
      } catch {
        // ignore transient poll error
      }
    };
    poll();
    const timer = setInterval(poll, 10000);
    return () => clearInterval(timer);
  }, [me]);

  const handleLoginSuccess = async (_user: UserProfile) => {
    setChecking(true);
    await fetchMe();
  };

  const handleLogout = async () => {
    await apiFetch("/api/auth/logout", { method: "POST" }).catch(() => {});
    setMe(null);
    setActiveTab("chat");
  };

  if (checking) {
    return (
      <div className="flex h-screen w-full items-center justify-center bg-phantom-bg font-mono text-xs uppercase tracking-widest text-phantom-muted">
        INITIALIZING RYAN_AI...
      </div>
    );
  }

  if (!me) {
    return <LoginPage onSuccess={handleLoginSuccess} />;
  }

  return (
    <PlatformLayout
      user={me.user}
      activeTab={activeTab}
      onSelectTab={setActiveTab}
      onLogout={handleLogout}
      clusterStatus={clusterStatus}
    >
      {activeTab === "chat" && (
        <ChatPage
          lang={me.user.preferred_language || "vi"}
          clusterStatus={clusterStatus}
        />
      )}
      {activeTab === "api" && (
        <ApiDashboardPage
          apiBaseUrl={me.platform.api_base_url}
          clusterStatus={clusterStatus}
        />
      )}
      {activeTab === "settings" && (
        <SettingsPage me={me} onRefreshMe={fetchMe} onLogout={handleLogout} />
      )}
      {activeTab === "admin" && me.user.role === "admin" && (
        <AdminPage apiBaseUrl={me.platform.api_base_url} />
      )}
    </PlatformLayout>
  );
};

export default App;
