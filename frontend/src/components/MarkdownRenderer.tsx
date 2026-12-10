import React, { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import hljs from "highlight.js";
import { Check, Copy } from "lucide-react";

interface CodeBlockProps {
  className?: string;
  children?: React.ReactNode;
}

const CodeBlock: React.FC<CodeBlockProps> = ({ className, children }) => {
  const [copied, setCopied] = useState(false);
  const raw = String(children || "").replace(/\n$/, "");
  const match = /language-(\w+)/.exec(className || "");

  if (!match && !raw.includes("\n")) {
    return (
      <code className="border border-phantom-border bg-phantom-elevated px-1.5 py-0.5 font-mono text-xs text-zinc-200">
        {children}
      </code>
    );
  }

  const lang = match ? match[1] : "text";
  let highlighted = raw;
  try {
    highlighted =
      lang !== "text" && hljs.getLanguage(lang)
        ? hljs.highlight(raw, { language: lang }).value
        : hljs.highlightAuto(raw).value;
  } catch {
    highlighted = raw;
  }

  const onCopy = () => {
    navigator.clipboard.writeText(raw);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="my-3 border border-phantom-border bg-[#09090b] phantom-chamfer-sm overflow-hidden">
      <div className="flex items-center justify-between border-b border-phantom-border bg-phantom-surface px-3 py-1.5">
        <span className="font-mono text-[11px] uppercase tracking-wider text-phantom-muted">
          {lang}
        </span>
        <button
          type="button"
          onClick={onCopy}
          className="inline-flex items-center gap-1 font-mono text-[11px] text-zinc-400 hover:text-white transition-colors"
        >
          {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
          {copied ? "COPIED" : "COPY"}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-xs leading-relaxed">
        <code
          className="hljs"
          dangerouslySetInnerHTML={{ __html: highlighted }}
        />
      </pre>
    </div>
  );
};

export const MarkdownRenderer: React.FC<{ content: string }> = ({ content }) => {
  return (
    <div className="prose prose-invert max-w-none text-sm leading-relaxed text-zinc-200 prose-p:my-2 prose-headings:font-display prose-headings:text-white prose-a:text-zinc-300 prose-a:underline prose-ul:my-2 prose-ol:my-2 prose-li:my-0.5 prose-blockquote:border-l-2 prose-blockquote:border-zinc-700 prose-blockquote:text-zinc-400 prose-table:border prose-table:border-phantom-border prose-th:border prose-th:border-phantom-border prose-th:px-2 prose-th:py-1 prose-td:border prose-td:border-phantom-border prose-td:px-2 prose-td:py-1">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ className, children }) {
            return <CodeBlock className={className}>{children}</CodeBlock>;
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
};
