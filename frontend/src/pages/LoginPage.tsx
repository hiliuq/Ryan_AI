import React, { useState } from "react";
import { KeyRound, Lock, Shield, Terminal } from "lucide-react";
import { apiFetch, ApiError, UserProfile } from "../services/api";

interface Props {
  onSuccess: (user: UserProfile) => void;
}

export const LoginPage: React.FC<Props> = ({ onSuccess }) => {
  const [mode, setMode] = useState<"access_key" | "admin">("access_key");
  const [accessKey, setAccessKey] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "access_key") {
        const res = await apiFetch<{ user: UserProfile }>("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({ access_key: accessKey.trim() }),
        });
        onSuccess(res.user);
      } else {
        const res = await apiFetch<{ user: UserProfile }>("/api/auth/admin-login", {
          method: "POST",
          body: JSON.stringify({ username: username.trim(), password }),
        });
        onSuccess(res.user);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Không thể kết nối tới máy chủ.");
      }
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="relative flex min-h-screen w-full items-center justify-center bg-phantom-bg p-4 text-phantom-text">
      <div className="pointer-events-none fixed inset-0 phantom-ambient" />
      <div className="pointer-events-none fixed inset-0 phantom-scanlines opacity-70" />

      <div className="relative z-10 w-full max-w-md border border-phantom-border bg-phantom-surface p-6 md:p-8 phantom-chamfer">
        {/* Header */}
        <div className="mb-6 flex items-center justify-between border-b border-phantom-border pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center border border-phantom-borderStrong bg-phantom-elevated phantom-chamfer-sm">
              <Terminal className="h-4 w-4 text-white" />
            </div>
            <div>
              <h1 className="font-display text-lg font-semibold tracking-wider text-white">
                RYAN_AI
              </h1>
              <p className="font-mono text-[11px] uppercase tracking-widest text-phantom-muted">
                QWEN2.5-VL-3B // ACCESS PORTAL
              </p>
            </div>
          </div>
          <span className="border border-phantom-border bg-phantom-bg px-2 py-0.5 font-mono text-[10px] uppercase tracking-widest text-zinc-400">
            v1.0
          </span>
        </div>

        {/* Mode Switcher */}
        <div className="mb-5 grid grid-cols-2 gap-2 border border-phantom-border bg-phantom-bg p-1">
          <button
            type="button"
            onClick={() => {
              setMode("access_key");
              setError(null);
            }}
            className={`flex items-center justify-center gap-1.5 py-2 font-mono text-xs uppercase tracking-wider transition-colors ${
              mode === "access_key"
                ? "bg-phantom-elevated text-white border border-phantom-borderStrong"
                : "text-phantom-muted hover:text-zinc-300"
            }`}
          >
            <KeyRound className="h-3.5 w-3.5" />
            Access Key
          </button>
          <button
            type="button"
            onClick={() => {
              setMode("admin");
              setError(null);
            }}
            className={`flex items-center justify-center gap-1.5 py-2 font-mono text-xs uppercase tracking-wider transition-colors ${
              mode === "admin"
                ? "bg-phantom-elevated text-white border border-phantom-borderStrong"
                : "text-phantom-muted hover:text-zinc-300"
            }`}
          >
            <Shield className="h-3.5 w-3.5" />
            Admin
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {mode === "access_key" ? (
            <div>
              <label className="mb-1.5 block font-mono text-[11px] uppercase tracking-wider text-phantom-muted">
                Access Key (cấp bởi quản trị viên)
              </label>
              <div className="relative">
                <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-phantom-muted" />
                <input
                  type="password"
                  required
                  value={accessKey}
                  onChange={(e) => setAccessKey(e.target.value)}
                  placeholder="ryan-ak-..."
                  autoComplete="off"
                  className="w-full border border-phantom-border bg-phantom-bg py-2.5 pl-9 pr-3 font-mono text-sm text-white placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none"
                />
              </div>
              <p className="mt-2 font-mono text-[11px] text-zinc-500">
                Access Key dùng để đăng nhập nền tảng. API Key (<code className="text-zinc-300">ryan-ai-...</code>) được tạo bên trong Dashboard.
              </p>
            </div>
          ) : (
            <>
              <div>
                <label className="mb-1.5 block font-mono text-[11px] uppercase tracking-wider text-phantom-muted">
                  Admin Username
                </label>
                <input
                  type="text"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="admin"
                  className="w-full border border-phantom-border bg-phantom-bg px-3 py-2.5 font-mono text-sm text-white placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1.5 block font-mono text-[11px] uppercase tracking-wider text-phantom-muted">
                  Password
                </label>
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                  className="w-full border border-phantom-border bg-phantom-bg px-3 py-2.5 font-mono text-sm text-white placeholder:text-zinc-600 focus:border-zinc-500 focus:outline-none"
                />
              </div>
            </>
          )}

          {error && (
            <div className="border border-red-500/40 bg-red-500/10 px-3 py-2 font-mono text-xs text-red-300">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full border border-zinc-300 bg-zinc-100 py-2.5 font-mono text-xs font-semibold uppercase tracking-widest text-black transition-colors hover:bg-white disabled:opacity-50 phantom-chamfer-sm"
          >
            {loading ? "VERIFYING..." : "AUTHENTICATE"}
          </button>
        </form>

        <div className="mt-6 flex items-center justify-between border-t border-phantom-border pt-4 font-mono text-[10px] uppercase tracking-wider text-zinc-600">
          <span>PHANTOM UI // ZERO-MOCK INFERENCE</span>
          <span>HTTPS / WSS</span>
        </div>
      </div>
    </div>
  );
};
