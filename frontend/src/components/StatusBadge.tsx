import React from "react";

interface Props {
  status: string;
}

const STYLE_MAP: Record<string, string> = {
  READY: "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
  ACTIVE: "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
  COMPLETED: "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
  LOADING: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  BUSY: "border-amber-500/40 bg-amber-500/10 text-amber-300",
  CONNECTING: "border-zinc-500/40 bg-zinc-500/10 text-zinc-300",
  OFFLINE: "border-zinc-700 bg-zinc-900 text-zinc-400",
  DISCONNECTED: "border-zinc-700 bg-zinc-900 text-zinc-400",
  REVOKED: "border-red-500/40 bg-red-500/10 text-red-400",
  ERROR: "border-red-500/40 bg-red-500/10 text-red-400",
  FAILED: "border-red-500/40 bg-red-500/10 text-red-400",
  QUOTA_EXHAUSTED: "border-red-500/40 bg-red-500/10 text-red-400",
};

export const StatusBadge: React.FC<Props> = ({ status }) => {
  const norm = (status || "OFFLINE").toUpperCase();
  const cls = STYLE_MAP[norm] || STYLE_MAP.OFFLINE;
  return (
    <span
      className={`inline-flex items-center gap-1.5 border px-2 py-0.5 font-mono text-[11px] tracking-wider uppercase phantom-chamfer-sm ${cls}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          norm === "READY" || norm === "ACTIVE"
            ? "bg-emerald-400"
            : norm === "LOADING" || norm === "BUSY"
              ? "bg-amber-400 animate-pulse"
              : norm === "ERROR" || norm === "QUOTA_EXHAUSTED" || norm === "REVOKED"
                ? "bg-red-400"
                : "bg-zinc-500"
        }`}
      />
      {norm}
    </span>
  );
};
