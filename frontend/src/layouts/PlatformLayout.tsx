import React from "react";
import {
  KeyRound,
  LogOut,
  MessageSquare,
  Settings,
  ShieldAlert,
  Terminal,
} from "lucide-react";
import { UserProfile } from "../services/api";
import { Lang, t } from "../services/i18n";
import { StatusBadge } from "../components/StatusBadge";

export type NavTab = "chat" | "api" | "settings" | "admin";

interface Props {
  user: UserProfile;
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  onLogout: () => void;
  clusterStatus: string;
  children: React.ReactNode;
}

export const PlatformLayout: React.FC<Props> = ({
  user,
  activeTab,
  onSelectTab,
  onLogout,
  clusterStatus,
  children,
}) => {
  const lang: Lang = user.preferred_language || "vi";

  const navItems: Array<{ id: NavTab; label: string; icon: React.ReactNode; adminOnly?: boolean }> = [
    { id: "chat", label: t(lang, "chat"), icon: <MessageSquare className="h-4 w-4" /> },
    { id: "api", label: t(lang, "api"), icon: <KeyRound className="h-4 w-4" /> },
    { id: "settings", label: t(lang, "settings"), icon: <Settings className="h-4 w-4" /> },
    {
      id: "admin",
      label: t(lang, "admin"),
      icon: <ShieldAlert className="h-4 w-4" />,
      adminOnly: true,
    },
  ];

  return (
    <div className="relative flex h-screen w-full flex-col bg-phantom-bg text-phantom-text overflow-hidden">
      {/* Subtle ambient + scanline layers */}
      <div className="pointer-events-none fixed inset-0 phantom-ambient" />
      <div className="pointer-events-none fixed inset-0 phantom-scanlines opacity-60" />

      {/* Top Navigation Bar */}
      <header className="relative z-10 flex h-14 shrink-0 items-center justify-between border-b border-phantom-border bg-phantom-surface/90 px-4">
        <div className="flex items-center gap-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-7 w-7 items-center justify-center border border-phantom-borderStrong bg-phantom-elevated phantom-chamfer-sm">
              <Terminal className="h-3.5 w-3.5 text-white" />
            </div>
            <div>
              <div className="font-display text-sm font-semibold tracking-wider text-white">
                RYAN_AI
              </div>
              <div className="font-mono text-[10px] tracking-widest text-phantom-muted">
                QWEN2.5-VL-3B // KAGGLE T4x2
              </div>
            </div>
          </div>

          <nav className="hidden md:flex items-center gap-1">
            {navItems
              .filter((item) => !item.adminOnly || user.role === "admin")
              .map((item) => {
                const active = activeTab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onSelectTab(item.id)}
                    className={`flex items-center gap-2 px-3 py-1.5 font-mono text-xs uppercase tracking-wider transition-colors border ${
                      active
                        ? "border-phantom-borderStrong bg-phantom-elevated text-white phantom-chamfer-sm"
                        : "border-transparent text-phantom-muted hover:text-zinc-200 hover:bg-white/[0.02]"
                    }`}
                  >
                    {item.icon}
                    {item.label}
                  </button>
                );
              })}
          </nav>
        </div>

        <div className="flex items-center gap-3">
          <div className="hidden sm:flex items-center gap-2 border border-phantom-border bg-phantom-bg px-2.5 py-1">
            <span className="font-mono text-[10px] uppercase tracking-wider text-phantom-muted">
              GPU WORKER
            </span>
            <StatusBadge status={clusterStatus} />
          </div>

          <div className="hidden sm:flex flex-col items-end font-mono text-[11px]">
            <span className="text-zinc-200">{user.username}</span>
            <span className="text-[10px] uppercase text-phantom-muted">
              {user.role}
            </span>
          </div>

          <button
            type="button"
            onClick={onLogout}
            title={t(lang, "logout")}
            className="flex items-center gap-1.5 border border-phantom-border bg-phantom-elevated px-2.5 py-1.5 font-mono text-xs text-zinc-300 hover:border-phantom-borderStrong hover:text-white transition-colors phantom-chamfer-sm"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">{t(lang, "logout")}</span>
          </button>
        </div>
      </header>

      {/* Mobile Nav */}
      <div className="relative z-10 flex md:hidden border-b border-phantom-border bg-phantom-surface px-2 py-1.5 gap-1 overflow-x-auto">
        {navItems
          .filter((item) => !item.adminOnly || user.role === "admin")
          .map((item) => {
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectTab(item.id)}
                className={`flex items-center gap-1.5 px-2.5 py-1 font-mono text-[11px] uppercase whitespace-nowrap border ${
                  active
                    ? "border-phantom-borderStrong bg-phantom-elevated text-white"
                    : "border-transparent text-phantom-muted"
                }`}
              >
                {item.icon}
                {item.label}
              </button>
            );
          })}
      </div>

      {/* Main Content */}
      <main className="relative z-10 flex-1 min-h-0 overflow-hidden">
        {children}
      </main>
    </div>
  );
};
