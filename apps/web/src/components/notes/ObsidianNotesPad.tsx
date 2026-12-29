"use client";

import { useEffect, useMemo, useState } from "react";
import { Columns2, Download, Eye, PenLine, Send } from "lucide-react";

interface ObsidianNotesPadProps {
  sessionId: string;
  sessionTitle?: string;
  onSendToClass: (text: string) => void;
  onContentChange?: (text: string) => void;
}

type PadMode = "write" | "split" | "preview";

function renderInlineMarkdown(line: string, keyPrefix: string) {
  const tokenRegex =
    /(\[\[[^\]]+\]\]|\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g;
  const parts = line.split(tokenRegex);
  return parts.map((part, idx) => {
    const key = `${keyPrefix}-${idx}`;
    if (part.startsWith("[[") && part.endsWith("]]")) {
      return (
        <span
          key={key}
          className="rounded bg-violet-500/20 px-1 py-0.5 font-medium text-violet-300 underline decoration-violet-400/50"
        >
          {part.slice(2, -2)}
        </span>
      );
    }
    if (part.startsWith("**") && part.endsWith("**")) {
      return (
        <strong key={key} className="font-semibold text-white">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("*") && part.endsWith("*")) {
      return (
        <em key={key} className="italic text-slate-200">
          {part.slice(1, -1)}
        </em>
      );
    }
    if (part.startsWith("`") && part.endsWith("`")) {
      return (
        <code
          key={key}
          className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[12px] text-emerald-300"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={key}>{part}</span>;
  });
}

function MarkdownPreview({ content }: { content: string }) {
  const blocks = useMemo(() => {
    const lines = content.split("\n");
    const out: React.ReactNode[] = [];
    let inCode = false;
    let codeBuf: string[] = [];

    const flushCode = (idx: number) => {
      if (!codeBuf.length) return;
      out.push(
        <pre
          key={`code-${idx}`}
          className="my-2 overflow-x-auto rounded-[var(--radius-md)] border border-slate-700/70 bg-[#11131a] p-3 font-mono text-xs text-slate-200"
        >
          <code>{codeBuf.join("\n")}</code>
        </pre>,
      );
      codeBuf = [];
    };

    lines.forEach((raw, idx) => {
      if (raw.trim().startsWith("```")) {
        if (inCode) {
          flushCode(idx);
          inCode = false;
        } else {
          inCode = true;
        }
        return;
      }
      if (inCode) {
        codeBuf.push(raw);
        return;
      }

      if (raw.startsWith("### ")) {
        out.push(
          <h3
            key={`h3-${idx}`}
            className="mt-3 mb-1 text-sm font-semibold text-violet-300"
          >
            {renderInlineMarkdown(raw.slice(4), `h3-${idx}`)}
          </h3>,
        );
      } else if (raw.startsWith("## ")) {
        out.push(
          <h2
            key={`h2-${idx}`}
            className="mt-4 mb-1.5 border-b border-slate-800 pb-1 text-base font-bold text-blue-300"
          >
            {renderInlineMarkdown(raw.slice(3), `h2-${idx}`)}
          </h2>,
        );
      } else if (raw.startsWith("# ")) {
        out.push(
          <h1
            key={`h1-${idx}`}
            className="mt-2 mb-2 text-lg font-bold text-white"
          >
            {renderInlineMarkdown(raw.slice(2), `h1-${idx}`)}
          </h1>,
        );
      } else if (raw.startsWith("> ")) {
        out.push(
          <blockquote
            key={`q-${idx}`}
            className="my-1.5 border-l-2 border-violet-400 bg-violet-500/10 py-1 pl-3 text-xs italic text-slate-200"
          >
            {renderInlineMarkdown(raw.slice(2), `q-${idx}`)}
          </blockquote>,
        );
      } else if (/^\s*[-*]\s+/.test(raw)) {
        const text = raw.replace(/^\s*[-*]\s+/, "");
        out.push(
          <div key={`li-${idx}`} className="flex gap-2 pl-2 text-xs text-slate-200">
            <span className="text-violet-400">•</span>
            <span>{renderInlineMarkdown(text, `li-${idx}`)}</span>
          </div>,
        );
      } else if (raw.trim() === "") {
        out.push(<div key={`sp-${idx}`} className="h-2" />);
      } else {
        out.push(
          <p key={`p-${idx}`} className="text-xs leading-relaxed text-slate-200">
            {renderInlineMarkdown(raw, `p-${idx}`)}
          </p>,
        );
      }
    });

    if (inCode) flushCode(lines.length);
    return out;
  }, [content]);

  if (!content.trim()) {
    return (
      <p className="text-xs italic text-slate-500">
        Nothing written yet. Start typing Markdown on the left...
      </p>
    );
  }

  return <div className="space-y-0.5">{blocks}</div>;
}

export function ObsidianNotesPad({
  sessionId,
  sessionTitle = "Classroom Notes",
  onSendToClass,
  onContentChange,
}: ObsidianNotesPadProps) {
  const storageKey = `feynman_notes_${sessionId}`;
  const [content, setContent] = useState("");
  const [mode, setMode] = useState<PadMode>("split");
  const [sentFlash, setSentFlash] = useState(false);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem(storageKey);
      const initial =
        saved !== null
          ? saved
          : `# ${sessionTitle}\n\n## Core Intuition\nExplain the idea in simple words here...\n\n## Key Links\n- [[Concept A]] connects to [[Concept B]]\n\n> Tip: Click **Send Note to Class** to teach purely by typing!\n`;
      setContent(initial);
      onContentChange?.(initial);
    } catch {
      // Ignore storage read errors
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [storageKey, sessionTitle]);

  const handleChange = (next: string) => {
    setContent(next);
    onContentChange?.(next);
    try {
      window.localStorage.setItem(storageKey, next);
    } catch {
      // Ignore storage quota errors
    }
  };

  const handleSend = () => {
    const trimmed = content.trim();
    if (!trimmed) return;
    onSendToClass(trimmed);
    setSentFlash(true);
    setTimeout(() => setSentFlash(false), 1500);
  };

  const handleDownload = () => {
    const blob = new Blob([content], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${sessionTitle.toLowerCase().replace(/[^a-z0-9]+/g, "-") || "notes"}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const wordCount = content.trim() ? content.trim().split(/\s+/).length : 0;

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden rounded-[var(--radius-lg)] border border-[var(--border-subtle)] bg-[#14161f]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-[#1a1d28] px-3 py-2">
        <div className="flex items-center gap-1 rounded-[var(--radius-sm)] border border-slate-700/70 bg-[#12141c] p-0.5">
          <button
            type="button"
            onClick={() => setMode("write")}
            className={`inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium transition ${mode === "write"
              ? "bg-violet-600/30 text-violet-200"
              : "text-slate-400 hover:text-slate-200"
              }`}
          >
            <PenLine className="h-3 w-3" />
            Write
          </button>
          <button
            type="button"
            onClick={() => setMode("split")}
            className={`inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium transition ${mode === "split"
              ? "bg-violet-600/30 text-violet-200"
              : "text-slate-400 hover:text-slate-200"
              }`}
          >
            <Columns2 className="h-3 w-3" />
            Split
          </button>
          <button
            type="button"
            onClick={() => setMode("preview")}
            className={`inline-flex items-center gap-1 rounded px-2 py-1 text-[11px] font-medium transition ${mode === "preview"
              ? "bg-violet-600/30 text-violet-200"
              : "text-slate-400 hover:text-slate-200"
              }`}
          >
            <Eye className="h-3 w-3" />
            Preview
          </button>
        </div>

        <div className="flex items-center gap-2">
          <span className="hidden text-[10px] text-slate-400 sm:inline">
            {wordCount} words · auto-saved
          </span>
          <button
            type="button"
            onClick={handleDownload}
            className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] border border-slate-700 bg-slate-800/70 px-2 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
            title="Download note as .md"
          >
            <Download className="h-3 w-3" />
            .md
          </button>
          <button
            type="button"
            disabled={!content.trim()}
            onClick={handleSend}
            className="inline-flex items-center gap-1 rounded-[var(--radius-sm)] bg-violet-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-violet-500 disabled:opacity-40"
          >
            <Send className="h-3 w-3" />
            {sentFlash ? "Sent!" : "Send Note to Class"}
          </button>
        </div>
      </div>

      <div
        className={`grid min-h-0 flex-1 ${mode === "split" ? "grid-cols-1 md:grid-cols-2" : "grid-cols-1"
          }`}
      >
        {mode === "write" || mode === "split" ? (
          <textarea
            value={content}
            onChange={(e) => handleChange(e.target.value)}
            placeholder="Write Markdown notes here... supports # headings, **bold**, *italic*, `code`, > quotes, and [[WikiLinks]]"
            spellCheck={false}
            className={`h-full min-h-[260px] w-full resize-none bg-[#14161f] p-4 font-mono text-xs leading-relaxed text-slate-100 outline-none placeholder:text-slate-600 ${mode === "split" ? "border-b border-slate-800 md:border-r md:border-b-0" : ""
              }`}
          />
        ) : null}

        {mode === "preview" || mode === "split" ? (
          <div className="h-full min-h-[260px] overflow-y-auto bg-[#171923] p-4">
            <MarkdownPreview content={content} />
          </div>
        ) : null}
      </div>
    </div>
  );
}
