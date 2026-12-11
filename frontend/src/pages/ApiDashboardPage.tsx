import React, { useEffect, useState } from "react";
import {
  Check,
  Copy,
  KeyRound,
  Plus,
  RefreshCw,
  ShieldOff,
  Terminal,
} from "lucide-react";
import { apiFetch, ApiKeyItem } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";

interface Props {
  apiBaseUrl: string;
  clusterStatus: string;
}

interface UsageSummary {
  period: string;
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  avg_latency_ms: number;
  active_api_keys: number;
}

interface UsageHistoryItem {
  id: string;
  api_key_id: string | null;
  model_id: string;
  endpoint: string;
  status_code: number;
  success: boolean;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  image_count: number;
  latency_ms: number;
  error_code: string | null;
  created_at: string;
}

export const ApiDashboardPage: React.FC<Props> = ({
  apiBaseUrl,
  clusterStatus,
}) => {
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [summary, setSummary] = useState<UsageSummary | null>(null);
  const [history, setHistory] = useState<UsageHistoryItem[]>([]);
  const [period, setPeriod] = useState<"day" | "week" | "month">("week");
  const [filterKeyId, setFilterKeyId] = useState<string>("");

  const [newKeyName, setNewKeyName] = useState("");
  const [newRpm, setNewRpm] = useState(30);
  const [revealedKey, setRevealedKey] = useState<string | null>(null);
  const [copiedTarget, setCopiedTarget] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const effectiveBaseUrl = apiBaseUrl || `${window.location.origin}/v1`;

  const loadData = async () => {
    try {
      const params = new URLSearchParams({ period });
      if (filterKeyId) params.set("api_key_id", filterKeyId);
      const [kRes, sRes, hRes] = await Promise.all([
        apiFetch<{ keys: ApiKeyItem[] }>("/api/keys"),
        apiFetch<UsageSummary>(`/api/usage/summary?${params}`),
        apiFetch<{ items: UsageHistoryItem[] }>(`/api/usage/history?${params}`),
      ]);
      setKeys(kRes.keys);
      setSummary(sRes);
      setHistory(hRes.items);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadData();
  }, [period, filterKeyId]);

  const copyText = (id: string, value: string) => {
    navigator.clipboard.writeText(value);
    setCopiedTarget(id);
    setTimeout(() => setCopiedTarget(null), 1500);
  };

  const handleCreateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newKeyName.trim()) return;
    setError(null);
    try {
      const res = await apiFetch<{ key: ApiKeyItem; plaintext_key: string }>(
        "/api/keys",
        {
          method: "POST",
          body: JSON.stringify({
            name: newKeyName.trim(),
            rate_limit_rpm: newRpm,
            daily_request_limit: 500,
          }),
        }
      );
      setRevealedKey(res.plaintext_key);
      setNewKeyName("");
      await loadData();
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const handleRotate = async (id: string) => {
    const res = await apiFetch<{ plaintext_key: string }>(
      `/api/keys/${id}/rotate`,
      { method: "POST" }
    );
    setRevealedKey(res.plaintext_key);
    await loadData();
  };

  const handleRevoke = async (id: string) => {
    await apiFetch(`/api/keys/${id}/revoke`, { method: "POST" });
    await loadData();
  };

  const sdkSnippet = `from openai import OpenAI

client = OpenAI(
    api_key="YOUR_RYAN_AI_KEY",
    base_url="${effectiveBaseUrl}"
)

response = client.chat.completions.create(
    model="qwen2.5-vl-7b-abliterated",
    messages=[{"role": "user", "content": "Xin chào Ryan_AI"}]
)
print(response.choices[0].message.content)`;

  return (
    <div className="h-full overflow-y-auto p-4 md:p-6">
      <div className="mx-auto max-w-6xl space-y-6">
        {/* Top Endpoint & Status Grid */}
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <div className="md:col-span-2 border border-phantom-border bg-phantom-surface p-4 phantom-chamfer-sm">
            <div className="mb-2 flex items-center justify-between">
              <span className="font-mono text-[11px] uppercase tracking-wider text-phantom-muted">
                OPENAI-COMPATIBLE BASE URL
              </span>
              <button
                type="button"
                onClick={() => copyText("baseurl", effectiveBaseUrl)}
                className="inline-flex items-center gap-1 border border-phantom-border bg-phantom-elevated px-2 py-1 font-mono text-[11px] text-zinc-200 hover:text-white"
              >
                {copiedTarget === "baseurl" ? (
                  <Check className="h-3 w-3 text-emerald-400" />
                ) : (
                  <Copy className="h-3 w-3" />
                )}
                {copiedTarget === "baseurl" ? "COPIED" : "COPY"}
              </button>
            </div>
            <div className="border border-phantom-border bg-phantom-bg px-3 py-2 font-mono text-sm text-white break-all">
              {effectiveBaseUrl}
            </div>
            <div className="mt-3 flex flex-wrap gap-4 font-mono text-xs text-zinc-400">
              <span>
                MODEL ID: <strong className="text-white">qwen2.5-vl-7b-abliterated</strong>
              </span>
              <span>
                API STATUS: <strong className="text-emerald-400">ONLINE</strong>
              </span>
            </div>
          </div>

          <div className="border border-phantom-border bg-phantom-surface p-4 phantom-chamfer-sm flex flex-col justify-between">
            <span className="font-mono text-[11px] uppercase tracking-wider text-phantom-muted">
              KAGGLE GPU WORKER STATUS
            </span>
            <div className="my-3">
              <StatusBadge status={clusterStatus} />
            </div>
            <p className="font-mono text-[11px] text-zinc-500">
              Tesla T4 x2 • huihui-ai/Qwen2.5-VL-7B-Instruct-abliterated
            </p>
          </div>
        </div>

        {/* One-time Key Reveal Banner */}
        {revealedKey && (
          <div className="border border-emerald-500/40 bg-emerald-500/10 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="font-mono text-xs font-semibold uppercase text-emerald-300">
                  API KEY MỚI — CHỈ HIỂN THỊ MỘT LẦN DUY NHẤT
                </p>
                <p className="mt-1 font-mono text-sm text-white break-all">
                  {revealedKey}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => copyText("newkey", revealedKey)}
                  className="inline-flex items-center gap-1.5 border border-emerald-400/50 bg-emerald-500/20 px-3 py-1.5 font-mono text-xs text-emerald-200 hover:bg-emerald-500/30"
                >
                  {copiedTarget === "newkey" ? (
                    <Check className="h-3.5 w-3.5" />
                  ) : (
                    <Copy className="h-3.5 w-3.5" />
                  )}
                  {copiedTarget === "newkey" ? "COPIED" : "COPY KEY"}
                </button>
                <button
                  type="button"
                  onClick={() => setRevealedKey(null)}
                  className="border border-phantom-border px-2.5 py-1.5 font-mono text-xs text-zinc-300 hover:text-white"
                >
                  ĐÓNG
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Usage Summary Cards */}
        <div className="border border-phantom-border bg-phantom-surface p-4">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
              THỐNG KÊ SỬ DỤNG
            </h2>
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={filterKeyId}
                onChange={(e) => setFilterKeyId(e.target.value)}
                className="border border-phantom-border bg-phantom-bg px-2.5 py-1 font-mono text-xs text-zinc-200"
              >
                <option value="">Tất cả API Keys</option>
                {keys.map((k) => (
                  <option key={k.id} value={k.id}>
                    {k.name} ({k.key_last4})
                  </option>
                ))}
              </select>
              {(["day", "week", "month"] as const).map((p) => (
                <button
                  key={p}
                  type="button"
                  onClick={() => setPeriod(p)}
                  className={`border px-2.5 py-1 font-mono text-xs uppercase ${
                    period === p
                      ? "border-phantom-borderStrong bg-phantom-elevated text-white"
                      : "border-phantom-border text-phantom-muted hover:text-zinc-200"
                  }`}
                >
                  {p === "day" ? "24H" : p === "week" ? "7D" : "30D"}
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {[
              { label: "REQUESTS", val: summary?.total_requests ?? 0 },
              { label: "SUCCESS", val: summary?.successful_requests ?? 0 },
              { label: "FAILED", val: summary?.failed_requests ?? 0 },
              {
                label: "TOKENS",
                val: (summary?.total_tokens ?? 0).toLocaleString(),
              },
              {
                label: "AVG LATENCY",
                val: `${summary?.avg_latency_ms ?? 0}ms`,
              },
            ].map((card) => (
              <div
                key={card.label}
                className="border border-phantom-border bg-phantom-bg p-3"
              >
                <div className="font-mono text-[10px] uppercase tracking-wider text-phantom-muted">
                  {card.label}
                </div>
                <div className="mt-1 font-mono text-lg font-semibold text-white">
                  {card.val}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Create & List API Keys */}
        <div className="border border-phantom-border bg-phantom-surface p-4">
          <div className="mb-4 flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-zinc-300" />
            <h2 className="font-display text-sm font-semibold uppercase tracking-wider text-white">
              QUẢN LÝ API KEYS
            </h2>
          </div>

          <form
            onSubmit={handleCreateKey}
            className="mb-4 flex flex-wrap items-end gap-3 border-b border-phantom-border pb-4"
          >
            <div className="flex-1 min-w-[200px]">
              <label className="mb-1 block font-mono text-[10px] uppercase text-phantom-muted">
                Tên API Key
              </label>
              <input
                type="text"
                required
                value={newKeyName}
                onChange={(e) => setNewKeyName(e.target.value)}
                placeholder="Production App / CLI Script..."
                className="w-full border border-phantom-border bg-phantom-bg px-3 py-2 font-mono text-xs text-white focus:border-zinc-500 focus:outline-none"
              />
            </div>
            <div className="w-32">
              <label className="mb-1 block font-mono text-[10px] uppercase text-phantom-muted">
                Rate Limit (RPM)
              </label>
              <input
                type="number"
                min={1}
                max={300}
                value={newRpm}
                onChange={(e) => setNewRpm(Number(e.target.value))}
                className="w-full border border-phantom-border bg-phantom-bg px-3 py-2 font-mono text-xs text-white"
              />
            </div>
            <button
              type="submit"
              className="flex items-center gap-1.5 border border-zinc-300 bg-zinc-100 px-4 py-2 font-mono text-xs font-semibold uppercase text-black hover:bg-white phantom-chamfer-sm"
            >
              <Plus className="h-3.5 w-3.5" />
              GENERATE KEY
            </button>
          </form>

          {error && (
            <p className="mb-3 font-mono text-xs text-red-400">{error}</p>
          )}

          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-xs">
              <thead>
                <tr className="border-b border-phantom-border text-[10px] uppercase text-phantom-muted">
                  <th className="py-2 pr-3">Name</th>
                  <th className="py-2 pr-3">Key</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Requests</th>
                  <th className="py-2 pr-3">RPM</th>
                  <th className="py-2 pr-3">Last Used</th>
                  <th className="py-2 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-phantom-border">
                {keys.map((k) => (
                  <tr key={k.id} className="hover:bg-white/[0.02]">
                    <td className="py-2.5 pr-3 text-white">{k.name}</td>
                    <td className="py-2.5 pr-3 text-zinc-400">{k.masked_key}</td>
                    <td className="py-2.5 pr-3">
                      <StatusBadge status={k.is_revoked ? "REVOKED" : "ACTIVE"} />
                    </td>
                    <td className="py-2.5 pr-3 text-zinc-300">{k.total_requests}</td>
                    <td className="py-2.5 pr-3 text-zinc-400">{k.rate_limit_rpm}</td>
                    <td className="py-2.5 pr-3 text-zinc-500">
                      {k.last_used_at
                        ? new Date(k.last_used_at).toLocaleString()
                        : "—"}
                    </td>
                    <td className="py-2.5 text-right space-x-2">
                      {!k.is_revoked && (
                        <>
                          <button
                            type="button"
                            onClick={() => handleRotate(k.id)}
                            className="inline-flex items-center gap-1 border border-phantom-border px-2 py-1 text-[11px] text-zinc-300 hover:text-white"
                          >
                            <RefreshCw className="h-3 w-3" />
                            Rotate
                          </button>
                          <button
                            type="button"
                            onClick={() => handleRevoke(k.id)}
                            className="inline-flex items-center gap-1 border border-red-500/40 px-2 py-1 text-[11px] text-red-400 hover:bg-red-500/10"
                          >
                            <ShieldOff className="h-3 w-3" />
                            Revoke
                          </button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
                {keys.length === 0 && (
                  <tr>
                    <td colSpan={7} className="py-4 text-center text-zinc-500">
                      Chưa có API Key nào.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* OpenAI SDK Snippet */}
        <div className="border border-phantom-border bg-phantom-surface p-4">
          <div className="mb-2 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Terminal className="h-4 w-4 text-zinc-300" />
              <span className="font-mono text-xs uppercase tracking-wider text-white">
                OPENAI PYTHON SDK QUICKSTART
              </span>
            </div>
            <button
              type="button"
              onClick={() => copyText("sdk", sdkSnippet)}
              className="inline-flex items-center gap-1 border border-phantom-border px-2 py-1 font-mono text-[11px] text-zinc-300 hover:text-white"
            >
              {copiedTarget === "sdk" ? (
                <Check className="h-3 w-3 text-emerald-400" />
              ) : (
                <Copy className="h-3 w-3" />
              )}
              {copiedTarget === "sdk" ? "COPIED" : "COPY"}
            </button>
          </div>
          <pre className="overflow-x-auto border border-phantom-border bg-phantom-bg p-3 font-mono text-xs text-zinc-200">
            {sdkSnippet}
          </pre>
        </div>

        {/* Request History */}
        <div className="border border-phantom-border bg-phantom-surface p-4">
          <h2 className="mb-3 font-display text-sm font-semibold uppercase tracking-wider text-white">
            LỊCH SỬ REQUEST GẦN ĐÂY
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left font-mono text-xs">
              <thead>
                <tr className="border-b border-phantom-border text-[10px] uppercase text-phantom-muted">
                  <th className="py-2 pr-3">Time</th>
                  <th className="py-2 pr-3">Endpoint</th>
                  <th className="py-2 pr-3">Status</th>
                  <th className="py-2 pr-3">Tokens (In/Out)</th>
                  <th className="py-2 pr-3">Images</th>
                  <th className="py-2 pr-3">Latency</th>
                  <th className="py-2">Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-phantom-border">
                {history.map((h) => (
                  <tr key={h.id}>
                    <td className="py-2 pr-3 text-zinc-400">
                      {new Date(h.created_at).toLocaleString()}
                    </td>
                    <td className="py-2 pr-3 text-zinc-200">{h.endpoint}</td>
                    <td className="py-2 pr-3">
                      <span
                        className={
                          h.success ? "text-emerald-400" : "text-red-400"
                        }
                      >
                        {h.status_code}
                      </span>
                    </td>
                    <td className="py-2 pr-3 text-zinc-300">
                      {h.input_tokens} / {h.output_tokens}
                    </td>
                    <td className="py-2 pr-3 text-zinc-400">{h.image_count}</td>
                    <td className="py-2 pr-3 text-zinc-400">{h.latency_ms}ms</td>
                    <td className="py-2 text-red-400">{h.error_code || "—"}</td>
                  </tr>
                ))}
                {history.length === 0 && (
                  <tr>
                    <td colSpan={7} className="py-4 text-center text-zinc-500">
                      Chưa có lịch sử request.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
