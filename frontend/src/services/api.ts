export interface UserProfile {
  id: string;
  username: string;
  display_name: string | null;
  role: "user" | "admin";
  preferred_language: "vi" | "en";
  daily_request_limit?: number;
  daily_token_limit?: number;
  created_at?: string;
  last_login_at?: string | null;
}

export interface MeResponse {
  user: UserProfile;
  platform: {
    api_base_url: string;
    default_model: string;
  };
  access_keys: Array<{
    id: string;
    label: string;
    masked_key: string;
    is_revoked: boolean;
    expires_at: string | null;
    last_used_at: string | null;
    created_at: string;
  }>;
  login_history: Array<{
    id: string;
    action: string;
    ip_address: string | null;
    created_at: string;
  }>;
}

export interface ApiKeyItem {
  id: string;
  name: string;
  masked_key: string;
  key_prefix: string;
  key_last4: string;
  scopes: string[];
  rate_limit_rpm: number;
  daily_request_limit: number;
  total_requests: number;
  is_revoked: boolean;
  expires_at: string | null;
  last_used_at: string | null;
  created_at: string;
}

export interface WorkerStatus {
  worker_id: string;
  status: string;
  model_id: string;
  gpu_count: number;
  active_jobs: number;
  max_concurrent_jobs: number;
  last_heartbeat_at: string | null;
  gpu_info?: Record<string, unknown>;
  runtime_version?: string | null;
  last_error?: string | null;
  uptime_seconds?: number;
}

export interface ConversationItem {
  id: string;
  title: string;
  model_id: string;
  created_at: string;
  updated_at: string;
}

export type MessageContent =
  | string
  | Array<
      | { type: "text"; text: string }
      | { type: "image_url"; image_url: { url: string; detail?: string } }
    >;

export interface MessageItem {
  id: string;
  role: "system" | "user" | "assistant";
  content: MessageContent;
  model_id?: string | null;
  input_tokens: number;
  output_tokens: number;
  latency_ms?: number | null;
  status: string;
  error_message?: string | null;
  created_at: string;
}

function getCookie(name: string): string {
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.split("=")[1]) : "";
}

export async function ensureCsrfToken(): Promise<string> {
  const existing = getCookie("ryan_ai_csrf");
  if (existing) return existing;
  const res = await fetch("/api/auth/csrf", { credentials: "include" });
  const data = await res.json();
  return data.csrf_token || getCookie("ryan_ai_csrf");
}

export class ApiError extends Error {
  code: string;
  status: number;
  constructor(message: string, code = "api_error", status = 400) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = await ensureCsrfToken();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  const res = await fetch(path, {
    ...options,
    method,
    headers,
    credentials: "include",
  });
  const text = await res.text();
  let json: Record<string, unknown> = {};
  try {
    json = text ? JSON.parse(text) : {};
  } catch {
    json = {};
  }
  if (!res.ok) {
    const detail = (json.detail || json.error || {}) as Record<string, string>;
    throw new ApiError(
      detail.message || `HTTP ${res.status}`,
      detail.code || "http_error",
      res.status
    );
  }
  return json as T;
}

export async function streamWebChat(
  payload: {
    conversation_id: string;
    content: MessageContent;
    model: string;
    temperature: number;
    top_p: number;
    max_tokens: number;
    regenerate?: boolean;
  },
  handlers: {
    onMeta: (meta: { job_id: string; message_id: string; model: string }) => void;
    onDelta: (delta: string) => void;
    onDone: (stats: {
      message_id: string;
      input_tokens: number;
      output_tokens: number;
      latency_ms: number;
    }) => void;
    onError: (err: { code: string; message: string }) => void;
  },
  signal?: AbortSignal
): Promise<void> {
  const csrf = await ensureCsrfToken();
  const res = await fetch("/api/chat/send", {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      "X-CSRF-Token": csrf,
    },
    body: JSON.stringify(payload),
    signal,
  });

  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    const detail = data.detail || {};
    handlers.onError({
      code: detail.code || "http_error",
      message: detail.message || `HTTP ${res.status}`,
    });
    return;
  }

  const reader = res.body?.getReader();
  if (!reader) {
    handlers.onError({ code: "stream_error", message: "Không có luồng SSE." });
    return;
  }

  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() || "";
    for (const frame of frames) {
      if (!frame.trim()) continue;
      let eventName = "message";
      let dataStr = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataStr += line.slice(5).trim();
        }
      }
      if (!dataStr) continue;
      try {
        const parsed = JSON.parse(dataStr);
        if (eventName === "meta") handlers.onMeta(parsed);
        else if (eventName === "delta") handlers.onDelta(parsed.delta || "");
        else if (eventName === "done") handlers.onDone(parsed);
        else if (eventName === "error") handlers.onError(parsed);
      } catch {
        // ignore malformed partial frame
      }
    }
  }
}
