import React, { useEffect, useState } from "react";
import {
  Activity,
  Ban,
  Check,
  Copy,
  Cpu,
  KeyRound,
  Plus,
  RefreshCw,
  ShieldOff,
  Users,
} from "lucide-react";
import { apiFetch, WorkerStatus } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";

interface AdminOverview {
  total_users: number;
  active_api_keys: number;
  active_access_keys: number;
  queue_length: number;
  usage_24h: {
    requests: number;
    success: number;
    failed: number;
    tokens: number;
  };
  workers: WorkerStatus[];
}

interface AdminUser {
  id: string;
  username: string;
  display_name: string | null;
  role: string;
  is_active: boolean;
  is_suspended: boolean;
  suspension_reason: string | null;
  daily_request_limit: number;
  daily_token_limit: number;
}

interface AdminAccessKey {
  id: string;
  user_id: string;
  username: string;
  label: string;
  masked_key: string;
  is_revoked: boolean;
  expires_at: string | null;
  last_used_at: string | null;
}

interface AdminApiKey {
  id: string;
  username: string;
  name: string;
  masked_key: string;
  total_requests: number;
  is_revoked: boolean;
}

interface AdminJob {
  id: string;
  worker_id: string | null;
  model_id: string;
  status: string;
  input_tokens: number;
  output_tokens: number;
  error_code: string | null;
  error_message: string | null;
  created_at: string;
}

interface Props {
  apiBaseUrl: string;
}

export const AdminPage: React.FC<Props> = ({ apiBaseUrl }) => {
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [accessKeys, setAccessKeys] = useState<AdminAccessKey[]>([]);
  const [apiKeys, setApiKeys] = useState<AdminApiKey[]>([]);
  const [jobs, setJobs] = useState<AdminJob[]>([]);
  const [maintenance, setMaintenance] = useState(false);

  const [newUsername, setNewUsername] = useState("");
  const [newLimit, setNewLimit] = useState(500);
  const [selectedUserId, setSelectedUserId] = useState("");
  const [akLabel, setAkLabel] = useState("Standard Access");
  const [akDays, setAkDays] = useState(30);
  const [revealedAk, setRevealedAk] = useState<string | null>(null);
  const [revealedApiKey, setRevealedApiKey] = useState<string | null>(null);
  const [apiKeyName, setApiKeyName] = useState("OpenAI Client");
  const [apiKeyRpm, setApiKeyRpm] = useState(30);
  const [apiKeyDailyLimit, setApiKeyDailyLimit] = useState(500);
  const [apiCopied, setApiCopied] = useState(false);
  const [copied, setCopied] = useState(false);

  const effectiveBaseUrl = apiBaseUrl || `${window.location.origin}/v1`;

  const loadAll = async () => {
    const [ov, us, ak, apik, jb, st] = await Promise.all([
      apiFetch<AdminOverview>("/api/admin/overview"),
      apiFetch<{ users: AdminUser[] }>("/api/admin/users"),
      apiFetch<{ access_keys: AdminAccessKey[] }>("/api/admin/access-keys"),
      apiFetch<{ api_keys: AdminApiKey[] }>("/api/admin/api-keys"),
      apiFetch<{ jobs: AdminJob[] }>("/api/admin/jobs"),
      apiFetch<{ settings: { maintenance_mode?: boolean } }>(
        "/api/admin/settings"
      ),
    ]);
    setOverview(ov);
    setUsers(us.users);
    if (!selectedUserId && us.users.length > 0) {
      setSelectedUserId(us.users[0].id);
    }
    setAccessKeys(ak.access_keys);
    setApiKeys(apik.api_keys);
    setJobs(jb.jobs);
    setMaintenance(Boolean(st.settings?.maintenance_mode));
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleCreateUser = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newUsername.trim()) return;
    await apiFetch("/api/admin/users", {
      method: "POST",
      body: JSON.stringify({
        username: newUsername.trim(),
        daily_request_limit: newLimit,
      }),
    });
    setNewUsername("");
    await loadAll();
  };

  const handleIssueAccessKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedUserId) return;
    const res = await apiFetch<{ plaintext_access_key: string }>(
      "/api/admin/access-keys",
      {
        method: "POST",
        body: JSON.stringify({
          user_id: selectedUserId,
          label: akLabel.trim() || "Access Key",
          expires_in_days: akDays > 0 ? akDays : null,
        }),
      }
    );
    setRevealedAk(res.plaintext_access_key);
    await loadAll();
  };

  const handleCreateApiKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedUserId || !apiKeyName.trim()) return;
    const res = await apiFetch<{ plaintext_key: string }>("/api/admin/api-keys", {
      method: "POST",
      body: JSON.stringify({
        user_id: selectedUserId,
        name: apiKeyName.trim(),
        rate_limit_rpm: apiKeyRpm,
        daily_request_limit: apiKeyDailyLimit,
      }),
    });
    setRevealedApiKey(res.plaintext_key);
    await loadAll();
  };

  const handleRotateApiKey = async (id: string) => {
    const res = await apiFetch<{ plaintext_key: string }>(
      `/api/admin/api-keys/${id}/rotate`,
      { method: "POST" }
    );
    setRevealedApiKey(res.plaintext_key);
    await loadAll();
  };

  const copyApiValue = async (value: string) => {
    await navigator.clipboard.writeText(value);
    setApiCopied(true);
    setTimeout(() => setApiCopied(false), 1500);
  };

  const toggleSuspend = async (u: AdminUser) => {
    await apiFetch(`/api/admin/users/${u.id}`, {
      method: "PATCH",
      body: JSON.stringify({
        is_suspended: !u.is_suspended,
        suspension_reason: !u.is_suspended ? "Tạm ngưng bởi Admin" : "",
      }),
    });
    await loadAll();
  };

  const toggleMaintenance = async () => {
    const next = !maintenance;
    await apiFetch("/api/admin/settings", {
      method: "PATCH",
      body: JSON.stringify({ maintenance_mode: next }),
    });
    setMaintenance(next);
  };

  return (
    <div className="h-full overflow-y-auto p-4 md:p-6">
      <div className="mx-auto max-w-6xl space-y-6">
        {/* Header + Refresh */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="font-display text-base font-semibold uppercase tracking-wider text-white">
              ADMIN CONTROL PANEL
            </h1>
            <p className="font-mono text-xs text-phantom-muted">
              Giám sát GPU Workers, cấp Access Key và kiểm soát hạn mức người dùng
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleMaintenance}
              className={`border px-3 py-1.5 font-mono text-xs uppercase ${
                maintenance
                  ? "border-red-500/50 bg-red-500/20 text-red-300"
                  : "border-phantom-border bg-phantom-surface text-zinc-300"
              }`}
            >
              MAINTENANCE: {maintenance ? "ON" : "OFF"}
            </button>
            <button
              type="button"
              onClick={loadAll}
              className="flex items-center gap-1.5 border border-phantom-border bg-phantom-elevated px-3 py-1.5 font-mono text-xs text-white hover:border-phantom-borderStrong"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              REFRESH
            </button>
          </div>
        </div>

        {/* Overview KPIs */}
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          {[
            { label: "USERS", val: overview?.total_users ?? 0 },
            { label: "ACTIVE ACCESS KEYS", val: overview?.active_access_keys ?? 0 },
            { label: "ACTIVE API KEYS", val: overview?.active_api_keys ?? 0 },
            { label: "QUEUE LENGTH", val: overview?.queue_length ?? 0 },
            { label: "24H REQUESTS", val: overview?.usage_24h.requests ?? 0 },
          ].map((k) => (
            <div
              key={k.label}
              className="border border-phantom-border bg-phantom-surface p-3 phantom-chamfer-sm"
            >
              <div className="font-mono text-[10px] uppercase text-phantom-muted">
                {k.label}
              </div>
              <div className="mt-1 font-mono text-xl font-semibold text-white">
                {k.val}
              </div>
            </div>
          ))}
        </div>

        {/* OpenAI-compatible integration */}
        <div className="border border-phantom-border bg-phantom-surface p-4 phantom-chamfer-sm">
          <div className="mb-4 flex items-center justify-between gap-3">
            <div>
              <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
                OPENAI API INTEGRATION
              </h2>
              <p className="mt-1 font-mono text-[11px] text-phantom-muted">
                Dùng với OpenAI SDK và các ứng dụng tương thích OpenAI.
              </p>
            </div>
            <button
              type="button"
              onClick={() => copyApiValue(effectiveBaseUrl)}
              className="inline-flex items-center gap-1 border border-phantom-border px-2.5 py-1.5 font-mono text-xs text-zinc-200 hover:text-white"
            >
              {apiCopied ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
              {apiCopied ? "COPIED" : "COPY BASE URL"}
            </button>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <div className="border border-phantom-border bg-phantom-bg p-3 md:col-span-2">
              <div className="font-mono text-[10px] uppercase text-phantom-muted">BASE URL</div>
              <div className="mt-2 break-all font-mono text-sm text-white">{effectiveBaseUrl}</div>
            </div>
            <div className="border border-phantom-border bg-phantom-bg p-3">
              <div className="font-mono text-[10px] uppercase text-phantom-muted">MODEL</div>
              <div className="mt-2 font-mono text-sm text-white">qwen2.5-vl-7b-abliterated</div>
            </div>
          </div>
          {revealedApiKey && (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border border-emerald-500/40 bg-emerald-500/10 p-3">
              <div className="min-w-0">
                <div className="font-mono text-[10px] font-semibold uppercase text-emerald-300">
                  API KEY — COPY NGAY, CHỈ HIỂN THỊ LẦN NÀY
                </div>
                <div className="mt-1 break-all font-mono text-sm text-white">{revealedApiKey}</div>
              </div>
              <button
                type="button"
                onClick={() => copyApiValue(revealedApiKey)}
                className="inline-flex items-center gap-1 border border-emerald-400/50 bg-emerald-500/20 px-3 py-1.5 font-mono text-xs text-emerald-200"
              >
                <Copy className="h-3.5 w-3.5" />
                {apiCopied ? "COPIED" : "COPY API KEY"}
              </button>
            </div>
          )}
          <form onSubmit={handleCreateApiKey} className="mt-4 flex flex-wrap items-end gap-3 border-t border-phantom-border pt-4">
            <div className="min-w-[180px] flex-1">
              <label className="mb-1 block font-mono text-[10px] uppercase text-phantom-muted">USER</label>
              <select value={selectedUserId} onChange={(e) => setSelectedUserId(e.target.value)} className="w-full border border-phantom-border bg-phantom-bg px-2 py-2 font-mono text-xs text-white">
                {users.map((u) => <option key={u.id} value={u.id}>{u.username}</option>)}
              </select>
            </div>
            <div className="min-w-[180px] flex-1">
              <label className="mb-1 block font-mono text-[10px] uppercase text-phantom-muted">KEY NAME</label>
              <input value={apiKeyName} onChange={(e) => setApiKeyName(e.target.value)} className="w-full border border-phantom-border bg-phantom-bg px-3 py-2 font-mono text-xs text-white" />
            </div>
            <div className="w-28">
              <label className="mb-1 block font-mono text-[10px] uppercase text-phantom-muted">RPM</label>
              <input type="number" min={1} max={300} value={apiKeyRpm} onChange={(e) => setApiKeyRpm(Number(e.target.value))} className="w-full border border-phantom-border bg-phantom-bg px-3 py-2 font-mono text-xs text-white" />
            </div>
            <div className="w-32">
              <label className="mb-1 block font-mono text-[10px] uppercase text-phantom-muted">DAILY LIMIT</label>
              <input type="number" min={1} max={50000} value={apiKeyDailyLimit} onChange={(e) => setApiKeyDailyLimit(Number(e.target.value))} className="w-full border border-phantom-border bg-phantom-bg px-3 py-2 font-mono text-xs text-white" />
            </div>
            <button type="submit" className="inline-flex items-center gap-1.5 border border-zinc-300 bg-zinc-100 px-4 py-2 font-mono text-xs font-semibold uppercase text-black hover:bg-white">
              <Plus className="h-3.5 w-3.5" /> GENERATE API KEY
            </button>
          </form>
        </div>

        {/* GPU Workers */}
        <div className="border border-phantom-border bg-phantom-surface p-4">
          <div className="mb-3 flex items-center gap-2">
            <Cpu className="h-4 w-4 text-zinc-300" />
            <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
              KAGGLE GPU WORKERS
            </h2>
          </div>
          <div className="space-y-2">
            {(overview?.workers || []).map((w) => (
              <div
                key={w.worker_id}
                className="flex flex-wrap items-center justify-between gap-3 border border-phantom-border bg-phantom-bg p-3 font-mono text-xs"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-white font-semibold">{w.worker_id}</span>
                    <StatusBadge status={w.status} />
                  </div>
                  <div className="mt-1 text-zinc-400">
                    Model: {w.model_id} • GPUs: {w.gpu_count} • Active Jobs:{" "}
                    {w.active_jobs} • Runtime: {w.runtime_version || "—"}
                  </div>
                  {w.last_error && (
                    <div className="mt-1 text-red-400">Last Error: {w.last_error}</div>
                  )}
                </div>
                <div className="text-right text-zinc-500">
                  <div>
                    Heartbeat:{" "}
                    {w.last_heartbeat_at
                      ? new Date(w.last_heartbeat_at).toLocaleTimeString()
                      : "—"}
                  </div>
                  <div>Uptime: {w.uptime_seconds || 0}s</div>
                </div>
              </div>
            ))}
            {(overview?.workers || []).length === 0 && (
              <p className="font-mono text-xs text-zinc-500">
                Chưa có Kaggle Worker nào kết nối.
              </p>
            )}
          </div>
        </div>

        {/* Issue Access Key Reveal */}
        {revealedAk && (
          <div className="border border-emerald-500/40 bg-emerald-500/10 p-4 font-mono">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-xs font-semibold uppercase text-emerald-300">
                  ACCESS KEY MỚI — LƯU LẠI NGAY
                </div>
                <div className="mt-1 text-sm text-white break-all">{revealedAk}</div>
              </div>
              <button
                type="button"
                onClick={() => {
                  navigator.clipboard.writeText(revealedAk);
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1500);
                }}
                className="inline-flex items-center gap-1 border border-emerald-400/50 bg-emerald-500/20 px-3 py-1.5 text-xs text-emerald-200"
              >
                {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                {copied ? "COPIED" : "COPY"}
              </button>
            </div>
          </div>
        )}

        {/* Users & Access Keys */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="border border-phantom-border bg-phantom-surface p-4">
            <div className="mb-3 flex items-center gap-2">
              <Users className="h-4 w-4 text-zinc-300" />
              <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
                NGƯỜI DÙNG
              </h2>
            </div>

            <form onSubmit={handleCreateUser} className="mb-4 flex gap-2">
              <input
                type="text"
                required
                value={newUsername}
                onChange={(e) => setNewUsername(e.target.value)}
                placeholder="username mới..."
                className="flex-1 border border-phantom-border bg-phantom-bg px-3 py-1.5 font-mono text-xs text-white"
              />
              <input
                type="number"
                min={1}
                value={newLimit}
                onChange={(e) => setNewLimit(Number(e.target.value))}
                className="w-24 border border-phantom-border bg-phantom-bg px-2 py-1.5 font-mono text-xs text-white"
              />
              <button
                type="submit"
                className="flex items-center gap-1 border border-zinc-300 bg-zinc-100 px-3 py-1.5 font-mono text-xs font-semibold text-black"
              >
                <Plus className="h-3.5 w-3.5" />
                TẠO
              </button>
            </form>

            <div className="space-y-2 max-h-64 overflow-y-auto font-mono text-xs">
              {users.map((u) => (
                <div
                  key={u.id}
                  className="flex items-center justify-between border border-phantom-border bg-phantom-bg p-2.5"
                >
                  <div>
                    <div className="text-white">
                      {u.username}{" "}
                      <span className="text-[10px] uppercase text-phantom-muted">
                        ({u.role})
                      </span>
                    </div>
                    <div className="text-[11px] text-zinc-500">
                      Limit: {u.daily_request_limit} req/day
                    </div>
                  </div>
                  {u.role !== "admin" && (
                    <button
                      type="button"
                      onClick={() => toggleSuspend(u)}
                      className={`inline-flex items-center gap-1 border px-2 py-1 text-[11px] ${
                        u.is_suspended
                          ? "border-emerald-500/40 text-emerald-300"
                          : "border-red-500/40 text-red-400"
                      }`}
                    >
                      <Ban className="h-3 w-3" />
                      {u.is_suspended ? "Mở khóa" : "Tạm ngưng"}
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="border border-phantom-border bg-phantom-surface p-4">
            <div className="mb-3 flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-zinc-300" />
              <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
                ACCESS KEYS
              </h2>
            </div>

            <form
              onSubmit={handleIssueAccessKey}
              className="mb-4 flex flex-wrap gap-2"
            >
              <select
                value={selectedUserId}
                onChange={(e) => setSelectedUserId(e.target.value)}
                className="border border-phantom-border bg-phantom-bg px-2 py-1.5 font-mono text-xs text-white"
              >
                {users.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.username}
                  </option>
                ))}
              </select>
              <input
                type="text"
                value={akLabel}
                onChange={(e) => setAkLabel(e.target.value)}
                placeholder="Label"
                className="flex-1 min-w-[100px] border border-phantom-border bg-phantom-bg px-2 py-1.5 font-mono text-xs text-white"
              />
              <input
                type="number"
                value={akDays}
                onChange={(e) => setAkDays(Number(e.target.value))}
                title="Ngày hết hạn"
                className="w-16 border border-phantom-border bg-phantom-bg px-2 py-1.5 font-mono text-xs text-white"
              />
              <button
                type="submit"
                className="border border-zinc-300 bg-zinc-100 px-3 py-1.5 font-mono text-xs font-semibold text-black"
              >
                CẤP KEY
              </button>
            </form>

            <div className="space-y-2 max-h-64 overflow-y-auto font-mono text-xs">
              {accessKeys.map((ak) => (
                <div
                  key={ak.id}
                  className="flex items-center justify-between border border-phantom-border bg-phantom-bg p-2.5"
                >
                  <div>
                    <div className="text-white">
                      {ak.username} — {ak.label}
                    </div>
                    <div className="text-[11px] text-zinc-500">{ak.masked_key}</div>
                  </div>
                  {ak.is_revoked ? (
                    <StatusBadge status="REVOKED" />
                  ) : (
                    <button
                      type="button"
                      onClick={async () => {
                        await apiFetch(`/api/admin/access-keys/${ak.id}/revoke`, {
                          method: "POST",
                        });
                        await loadAll();
                      }}
                      className="inline-flex items-center gap-1 border border-red-500/40 px-2 py-1 text-[11px] text-red-400"
                    >
                      <ShieldOff className="h-3 w-3" />
                      Thu hồi
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* All API Keys & Recent Jobs */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <div className="border border-phantom-border bg-phantom-surface p-4">
            <h2 className="mb-3 font-display text-sm font-semibold uppercase tracking-wider text-white">
              TOÀN BỘ API KEYS
            </h2>
            <div className="space-y-2 max-h-64 overflow-y-auto font-mono text-xs">
              {apiKeys.map((k) => (
                <div
                  key={k.id}
                  className="flex items-center justify-between border border-phantom-border bg-phantom-bg p-2.5"
                >
                  <div>
                    <div className="text-white">
                      {k.username} / {k.name}
                    </div>
                    <div className="text-[11px] text-zinc-500">
                      {k.masked_key} • {k.total_requests} reqs
                    </div>
                  </div>
                  {k.is_revoked ? (
                    <StatusBadge status="REVOKED" />
                  ) : (
                    <div className="flex gap-2">
                      <button type="button" onClick={() => handleRotateApiKey(k.id)} className="inline-flex items-center gap-1 border border-phantom-border px-2 py-1 text-[11px] text-zinc-300 hover:text-white">
                        <RefreshCw className="h-3 w-3" /> Rotate
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await apiFetch(`/api/admin/api-keys/${k.id}/revoke`, { method: "POST" });
                          await loadAll();
                        }}
                        className="border border-red-500/40 px-2 py-1 text-[11px] text-red-400"
                      >
                        Revoke
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="border border-phantom-border bg-phantom-surface p-4">
            <div className="mb-3 flex items-center gap-2">
              <Activity className="h-4 w-4 text-zinc-300" />
              <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
                INFERENCE JOBS & ERRORS
              </h2>
            </div>
            <div className="space-y-2 max-h-64 overflow-y-auto font-mono text-xs">
              {jobs.map((j) => (
                <div
                  key={j.id}
                  className="border border-phantom-border bg-phantom-bg p-2.5"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-zinc-300">{j.id.slice(0, 8)}</span>
                    <StatusBadge status={j.status} />
                  </div>
                  <div className="mt-1 text-[11px] text-zinc-500">
                    Worker: {j.worker_id || "—"} • Tokens: {j.input_tokens}/
                    {j.output_tokens}
                  </div>
                  {j.error_message && (
                    <div className="mt-1 text-[11px] text-red-400">
                      {j.error_code}: {j.error_message}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
