import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Check,
  Copy,
  ImagePlus,
  MessageSquarePlus,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Send,
  Square,
  Trash2,
  X,
} from "lucide-react";
import {
  apiFetch,
  ConversationItem,
  MessageContent,
  MessageItem,
  streamWebChat,
} from "../services/api";
import { Lang, t } from "../services/i18n";
import { MarkdownRenderer } from "../components/MarkdownRenderer";
import { StatusBadge } from "../components/StatusBadge";

interface Props {
  lang: Lang;
  clusterStatus: string;
}

export const ChatPage: React.FC<Props> = ({ lang, clusterStatus }) => {
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<MessageItem[]>([]);
  const [inputText, setInputText] = useState("");
  const [images, setImages] = useState<string[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [activeJobId, setActiveJobId] = useState<string | null>(null);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadConversations = async () => {
    try {
      const res = await apiFetch<{ conversations: ConversationItem[] }>(
        "/api/conversations"
      );
      setConversations(res.conversations);
      if (!activeConvId && res.conversations.length > 0) {
        setActiveConvId(res.conversations[0].id);
      }
    } catch {
      // ignore initial error
    }
  };

  useEffect(() => {
    loadConversations();
  }, []);

  useEffect(() => {
    if (!activeConvId) {
      setMessages([]);
      return;
    }
    apiFetch<{ messages: MessageItem[] }>(
      `/api/conversations/${activeConvId}/messages`
    )
      .then((res) => setMessages(res.messages))
      .catch(() => setMessages([]));
  }, [activeConvId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);

  const handleNewChat = async () => {
    const res = await apiFetch<{ conversation: ConversationItem }>(
      "/api/conversations",
      {
        method: "POST",
        body: JSON.stringify({
          title: lang === "vi" ? "Phiên trò chuyện mới" : "New Chat",
          model_id: "qwen2.5-vl-7b-abliterated",
        }),
      }
    );
    setConversations((prev) => [res.conversation, ...prev]);
    setActiveConvId(res.conversation.id);
    setMessages([]);
    setErrorBanner(null);
  };

  const handleDeleteChat = async (id: string, e: React.MouseEvent) => {
    e.stopPropagation();
    await apiFetch(`/api/conversations/${id}`, { method: "DELETE" });
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (activeConvId === id) {
      setActiveConvId(null);
      setMessages([]);
    }
  };

  const handleImageSelect = (files: FileList | null) => {
    if (!files) return;
    Array.from(files)
      .slice(0, 4 - images.length)
      .forEach((file) => {
        if (!file.type.startsWith("image/")) return;
        const reader = new FileReader();
        reader.onload = () => {
          if (typeof reader.result === "string") {
            setImages((prev) => [...prev.slice(0, 3), reader.result as string]);
          }
        };
        reader.readAsDataURL(file);
      });
  };

  const sendMessage = async (regenerate = false) => {
    if (streaming) return;
    if (!regenerate && !inputText.trim() && images.length === 0) return;

    setErrorBanner(null);
    let convId = activeConvId;
    if (!convId) {
      const created = await apiFetch<{ conversation: ConversationItem }>(
        "/api/conversations",
        {
          method: "POST",
          body: JSON.stringify({
            title: inputText.trim().slice(0, 50) || "Phiên trò chuyện mới",
          model_id: "qwen2.5-vl-7b-abliterated",
          }),
        }
      );
      convId = created.conversation.id;
      setConversations((prev) => [created.conversation, ...prev]);
      setActiveConvId(convId);
    }

    let payloadContent: MessageContent = inputText.trim();
    if (!regenerate && images.length > 0) {
      const parts: Array<
        | { type: "text"; text: string }
        | { type: "image_url"; image_url: { url: string; detail: "auto" } }
      > = [];
      if (inputText.trim()) {
        parts.push({ type: "text", text: inputText.trim() });
      }
      for (const img of images) {
        parts.push({ type: "image_url", image_url: { url: img, detail: "auto" } });
      }
      payloadContent = parts;
    }

    const tempAssistantId = `temp-assistant-${Date.now()}`;
    if (regenerate) {
      setMessages((prev) => {
        const copy = [...prev];
        if (copy.length > 0 && copy[copy.length - 1].role === "assistant") {
          copy.pop();
        }
        return [
          ...copy,
          {
            id: tempAssistantId,
            role: "assistant",
            content: "",
          model_id: "qwen2.5-vl-7b-abliterated",
            input_tokens: 0,
            output_tokens: 0,
            status: "streaming",
            created_at: new Date().toISOString(),
          },
        ];
      });
    } else {
      const userMsg: MessageItem = {
        id: `temp-user-${Date.now()}`,
        role: "user",
        content: payloadContent,
        model_id: "qwen2.5-vl-7b-abliterated",
        input_tokens: 0,
        output_tokens: 0,
        status: "completed",
        created_at: new Date().toISOString(),
      };
      const assistantMsg: MessageItem = {
        id: tempAssistantId,
        role: "assistant",
        content: "",
        model_id: "qwen2.5-vl-7b-abliterated",
        input_tokens: 0,
        output_tokens: 0,
        status: "streaming",
        created_at: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, userMsg, assistantMsg]);
      setInputText("");
      setImages([]);
    }

    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamWebChat(
        {
          conversation_id: convId,
          content: regenerate ? "" : payloadContent,
          model: "qwen2.5-vl-7b-abliterated",
          temperature: 0.7,
          top_p: 0.8,
          max_tokens: 2048,
          regenerate,
        },
        {
          onMeta: (meta) => {
            setActiveJobId(meta.job_id);
          },
          onDelta: (delta) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? { ...m, content: `${typeof m.content === "string" ? m.content : ""}${delta}` }
                  : m
              )
            );
          },
          onDone: (stats) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? {
                      ...m,
                      id: stats.message_id,
                      status: "completed",
                      input_tokens: stats.input_tokens,
                      output_tokens: stats.output_tokens,
                      latency_ms: stats.latency_ms,
                    }
                  : m
              )
            );
            loadConversations();
          },
          onError: (err) => {
            setErrorBanner(err.message);
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? { ...m, status: "error", error_message: err.message }
                  : m
              )
            );
          },
        },
        controller.signal
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setErrorBanner("Mất kết nối luồng suy luận.");
      }
    } finally {
      setStreaming(false);
      setActiveJobId(null);
      abortRef.current = null;
    }
  };

  const handleStop = async () => {
    if (activeJobId) {
      apiFetch(`/api/chat/stop/${activeJobId}`, { method: "POST" }).catch(() => {});
    }
    abortRef.current?.abort();
    setStreaming(false);
  };

  const renderMessageContent = (content: MessageContent) => {
    if (typeof content === "string") {
      return <MarkdownRenderer content={content} />;
    }
    return (
      <div className="space-y-2">
        <div className="flex flex-wrap gap-2">
          {content
            .filter((p) => p.type === "image_url")
            .map((p, idx) => (
              <img
                key={idx}
                src={p.type === "image_url" ? p.image_url.url : ""}
                alt="uploaded"
                className="max-h-56 border border-phantom-border object-contain bg-black"
              />
            ))}
        </div>
        {content
          .filter((p) => p.type === "text")
          .map((p, idx) => (
            <MarkdownRenderer
              key={idx}
              content={p.type === "text" ? p.text : ""}
            />
          ))}
      </div>
    );
  };

  const copyMessage = (id: string, content: MessageContent) => {
    const text =
      typeof content === "string"
        ? content
        : content
            .filter((p) => p.type === "text")
            .map((p) => (p.type === "text" ? p.text : ""))
            .join("\n");
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1500);
  };

  return (
    <div className="flex h-full w-full overflow-hidden">
      {/* Sidebar */}
      {sidebarOpen && (
        <aside className="flex w-64 shrink-0 flex-col border-r border-phantom-border bg-phantom-surface/80">
          <div className="flex items-center justify-between border-b border-phantom-border p-3">
            <button
              type="button"
              onClick={handleNewChat}
              className="flex flex-1 items-center justify-center gap-2 border border-phantom-borderStrong bg-phantom-elevated px-3 py-2 font-mono text-xs uppercase tracking-wider text-white hover:bg-zinc-800 transition-colors phantom-chamfer-sm"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" />
              {t(lang, "newChat")}
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-2 space-y-1">
            {conversations.map((c) => (
              <div
                key={c.id}
                onClick={() => setActiveConvId(c.id)}
                className={`group flex cursor-pointer items-center justify-between border px-2.5 py-2 text-xs transition-colors ${
                  activeConvId === c.id
                    ? "border-phantom-borderStrong bg-phantom-elevated text-white"
                    : "border-transparent text-zinc-400 hover:bg-white/[0.02] hover:text-zinc-200"
                }`}
              >
                <span className="truncate pr-2 font-sans">{c.title}</span>
                <button
                  type="button"
                  onClick={(e) => handleDeleteChat(c.id, e)}
                  className="opacity-0 group-hover:opacity-100 text-zinc-500 hover:text-red-400"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
        </aside>
      )}

      {/* Main Chat Panel */}
      <section className="flex flex-1 flex-col min-w-0 bg-phantom-bg">
        {/* Sub-header */}
        <div className="flex h-11 shrink-0 items-center justify-between border-b border-phantom-border bg-phantom-surface/40 px-4">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen((v) => !v)}
              className="text-phantom-muted hover:text-white"
            >
              {sidebarOpen ? (
                <PanelLeftClose className="h-4 w-4" />
              ) : (
                <PanelLeftOpen className="h-4 w-4" />
              )}
            </button>
            <span className="font-mono text-xs text-zinc-300">
              MODEL: <strong className="text-white">qwen2.5-vl-7b-abliterated</strong>
            </span>
          </div>
          <div className="flex items-center gap-2">
            {streaming && (
              <span className="font-mono text-[11px] uppercase tracking-wider text-amber-300 animate-pulse">
                INFERENCE STREAMING...
              </span>
            )}
            <StatusBadge status={clusterStatus} />
          </div>
        </div>

        {/* Worker Offline Banner */}
        {clusterStatus !== "READY" && (
          <div className="flex items-center gap-2 border-b border-amber-500/30 bg-amber-500/10 px-4 py-2 font-mono text-xs text-amber-200">
            <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
            <span>
              {clusterStatus === "LOADING"
                ? "Model Qwen2.5-VL-7B đang được khởi động trên Kaggle GPU..."
                : clusterStatus === "QUOTA_EXHAUSTED"
                  ? "Kaggle GPU đã hết quota phiên hiện tại."
                  : t(lang, "noWorkerWarning")}
            </span>
          </div>
        )}

        {errorBanner && (
          <div className="flex items-center justify-between border-b border-red-500/30 bg-red-500/10 px-4 py-2 font-mono text-xs text-red-300">
            <span>{errorBanner}</span>
            <button type="button" onClick={() => setErrorBanner(null)}>
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Messages */}
        <div className="flex-1 overflow-y-auto px-4 py-6">
          <div className="mx-auto max-w-3xl space-y-5">
            {messages.length === 0 && (
              <div className="border border-phantom-border bg-phantom-surface/60 p-8 text-center phantom-chamfer">
                <p className="font-display text-base font-medium text-white">
                  RYAN_AI // QWEN2.5-VL-3B-INSTRUCT
                </p>
                <p className="mt-2 font-mono text-xs text-phantom-muted">
                  Suy luận trực tiếp trên Kaggle NVIDIA Tesla T4 x2. Hỗ trợ văn bản, code, phân tích ảnh và OCR.
                </p>
              </div>
            )}

            {messages.map((m, idx) => {
              const isUser = m.role === "user";
              const isLastAssistant =
                !isUser && idx === messages.length - 1 && !streaming;
              return (
                <div
                  key={m.id}
                  className={`border p-4 ${
                    isUser
                      ? "border-phantom-borderStrong bg-phantom-elevated/80 ml-8 phantom-chamfer-sm"
                      : "border-phantom-border bg-phantom-surface/70 mr-4"
                  }`}
                >
                  <div className="mb-2 flex items-center justify-between font-mono text-[11px] uppercase tracking-wider text-phantom-muted">
                    <span>{isUser ? "USER" : "QWEN2.5-VL-3B"}</span>
                    <div className="flex items-center gap-3">
                      {!isUser && m.output_tokens > 0 && (
                        <span>
                          {m.input_tokens} in / {m.output_tokens} out •{" "}
                          {m.latency_ms}ms
                        </span>
                      )}
                      {!isUser && (
                        <button
                          type="button"
                          onClick={() => copyMessage(m.id, m.content)}
                          className="inline-flex items-center gap-1 hover:text-white"
                        >
                          {copiedId === m.id ? (
                            <Check className="h-3 w-3 text-emerald-400" />
                          ) : (
                            <Copy className="h-3 w-3" />
                          )}
                          {copiedId === m.id ? t(lang, "copied") : t(lang, "copy")}
                        </button>
                      )}
                      {isLastAssistant && (
                        <button
                          type="button"
                          onClick={() => sendMessage(true)}
                          className="inline-flex items-center gap-1 hover:text-white"
                        >
                          <RefreshCw className="h-3 w-3" />
                          {t(lang, "regenerate")}
                        </button>
                      )}
                    </div>
                  </div>

                  {m.status === "streaming" && !m.content ? (
                    <span className="font-mono text-xs text-zinc-400 animate-pulse">
                      ▌ Đang suy luận trên GPU...
                    </span>
                  ) : (
                    renderMessageContent(m.content)
                  )}

                  {m.error_message && (
                    <p className="mt-2 font-mono text-xs text-red-400">
                      [ERROR] {m.error_message}
                    </p>
                  )}
                </div>
              );
            })}
            <div ref={bottomRef} />
          </div>
        </div>

        {/* Input Composer */}
        <div className="shrink-0 border-t border-phantom-border bg-phantom-surface/80 p-4">
          <div className="mx-auto max-w-3xl">
            {images.length > 0 && (
              <div className="mb-2 flex flex-wrap gap-2">
                {images.map((src, idx) => (
                  <div
                    key={idx}
                    className="relative border border-phantom-border bg-black p-1"
                  >
                    <img
                      src={src}
                      alt="preview"
                      className="h-16 w-16 object-cover"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setImages((prev) => prev.filter((_, i) => i !== idx))
                      }
                      className="absolute -right-1.5 -top-1.5 bg-zinc-900 border border-phantom-border p-0.5 text-zinc-300 hover:text-white"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="flex items-end gap-2 border border-phantom-border bg-phantom-bg p-2 focus-within:border-zinc-500">
              <input
                ref={fileInputRef}
                type="file"
                accept="image/png,image/jpeg,image/webp,image/gif"
                multiple
                className="hidden"
                onChange={(e) => handleImageSelect(e.target.files)}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                title={t(lang, "uploadImage")}
                className="p-2 text-phantom-muted hover:text-white transition-colors"
              >
                <ImagePlus className="h-4 w-4" />
              </button>

              <textarea
                rows={2}
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    sendMessage(false);
                  }
                }}
                placeholder={t(lang, "placeholder")}
                className="flex-1 resize-none bg-transparent py-1.5 text-sm text-white placeholder:text-zinc-600 focus:outline-none"
              />

              {streaming ? (
                <button
                  type="button"
                  onClick={handleStop}
                  className="flex items-center gap-1.5 border border-red-500/50 bg-red-500/10 px-3 py-2 font-mono text-xs uppercase text-red-300 hover:bg-red-500/20"
                >
                  <Square className="h-3.5 w-3.5" />
                  {t(lang, "stop")}
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => sendMessage(false)}
                  className="flex items-center gap-1.5 border border-zinc-300 bg-zinc-100 px-3.5 py-2 font-mono text-xs font-semibold uppercase text-black hover:bg-white transition-colors phantom-chamfer-sm"
                >
                  <Send className="h-3.5 w-3.5" />
                  {t(lang, "send")}
                </button>
              )}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
};
