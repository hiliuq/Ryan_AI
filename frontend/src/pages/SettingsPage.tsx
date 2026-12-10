import React from "react";
import { Globe, LogOut, ShieldCheck, User } from "lucide-react";
import { apiFetch, MeResponse } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";

interface Props {
  me: MeResponse;
  onRefreshMe: () => Promise<void>;
  onLogout: () => void;
}

export const SettingsPage: React.FC<Props> = ({ me, onRefreshMe, onLogout }) => {
  const switchLang = async (lang: "vi" | "en") => {
    await apiFetch("/api/auth/language", {
      method: "PATCH",
      body: JSON.stringify({ preferred_language: lang }),
    });
    await onRefreshMe();
  };

  return (
    <div className="h-full overflow-y-auto p-4 md:p-6">
      <div className="mx-auto max-w-4xl space-y-6">
        {/* User Profile */}
        <div className="border border-phantom-border bg-phantom-surface p-5 phantom-chamfer-sm">
          <div className="mb-4 flex items-center justify-between border-b border-phantom-border pb-3">
            <div className="flex items-center gap-2">
              <User className="h-4 w-4 text-white" />
              <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
                THÔNG TIN TÀI KHOẢN
              </h2>
            </div>
            <button
              type="button"
              onClick={onLogout}
              className="flex items-center gap-1.5 border border-red-500/40 bg-red-500/10 px-3 py-1.5 font-mono text-xs text-red-300 hover:bg-red-500/20"
            >
              <LogOut className="h-3.5 w-3.5" />
              ĐĂNG XUẤT
            </button>
          </div>

          <div className="grid grid-cols-1 gap-4 font-mono text-xs sm:grid-cols-2">
            <div>
              <span className="text-phantom-muted">USERNAME:</span>{" "}
              <span className="text-white">{me.user.username}</span>
            </div>
            <div>
              <span className="text-phantom-muted">ROLE:</span>{" "}
              <span className="uppercase text-white">{me.user.role}</span>
            </div>
            <div>
              <span className="text-phantom-muted">DAILY REQUEST LIMIT:</span>{" "}
              <span className="text-white">{me.user.daily_request_limit}</span>
            </div>
            <div>
              <span className="text-phantom-muted">DAILY TOKEN LIMIT:</span>{" "}
              <span className="text-white">
                {(me.user.daily_token_limit || 0).toLocaleString()}
              </span>
            </div>
          </div>
        </div>

        {/* Language */}
        <div className="border border-phantom-border bg-phantom-surface p-5">
          <div className="mb-3 flex items-center gap-2">
            <Globe className="h-4 w-4 text-white" />
            <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
              NGÔN NGỮ GIAO DIỆN
            </h2>
          </div>
          <div className="flex gap-2">
            {(["vi", "en"] as const).map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => switchLang(lang)}
                className={`border px-4 py-2 font-mono text-xs uppercase ${
                  me.user.preferred_language === lang
                    ? "border-phantom-borderStrong bg-phantom-elevated text-white"
                    : "border-phantom-border text-phantom-muted hover:text-white"
                }`}
              >
                {lang === "vi" ? "Tiếng Việt (VI)" : "English (EN)"}
              </button>
            ))}
          </div>
        </div>

        {/* Access Keys */}
        <div className="border border-phantom-border bg-phantom-surface p-5">
          <div className="mb-3 flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-white" />
            <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
              ACCESS KEYS CỦA BẠN
            </h2>
          </div>
          <div className="space-y-2 font-mono text-xs">
            {me.access_keys.map((ak) => (
              <div
                key={ak.id}
                className="flex flex-wrap items-center justify-between border border-phantom-border bg-phantom-bg p-3"
              >
                <div>
                  <div className="text-white">{ak.label}</div>
                  <div className="text-zinc-500">{ak.masked_key}</div>
                </div>
                <StatusBadge status={ak.is_revoked ? "REVOKED" : "ACTIVE"} />
              </div>
            ))}
            {me.access_keys.length === 0 && (
              <p className="text-zinc-500">Không có Access Key gắn với tài khoản này.</p>
            )}
          </div>
        </div>

        {/* Login History */}
        <div className="border border-phantom-border bg-phantom-surface p-5">
          <h2 className="mb-3 font-display text-sm font-semibold uppercase tracking-wider text-white">
            LỊCH SỬ TRUY CẬP GẦN ĐÂY
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-xs">
              <thead>
                <tr className="border-b border-phantom-border text-[10px] uppercase text-phantom-muted">
                  <th className="py-2 pr-3">Event</th>
                  <th className="py-2 pr-3">IP Address</th>
                  <th className="py-2">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-phantom-border">
                {me.login_history.map((l) => (
                  <tr key={l.id}>
                    <td className="py-2 pr-3 text-zinc-200">{l.action}</td>
                    <td className="py-2 pr-3 text-zinc-400">{l.ip_address || "—"}</td>
                    <td className="py-2 text-zinc-500">
                      {new Date(l.created_at).toLocaleString()}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
