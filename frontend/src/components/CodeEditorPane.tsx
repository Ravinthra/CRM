import Editor, { loader } from "@monaco-editor/react";
import * as monaco from "monaco-editor";
import editorWorker from "monaco-editor/editor/editor.worker.js?worker";
import jsonWorker from "monaco-editor/language/json/json.worker.js?worker";
import tsWorker from "monaco-editor/language/typescript/ts.worker.js?worker";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import type { CodeLanguageValue } from "@/lib/api";

const isBrowserWithWorker =
  typeof window !== "undefined" &&
  typeof Worker !== "undefined" &&
  !navigator.userAgent.toLowerCase().includes("jsdom");

let monacoConfigured = false;
if (isBrowserWithWorker && !monacoConfigured) {
  (self as unknown as { MonacoEnvironment?: { getWorker: (id: string, label: string) => Worker } })
    .MonacoEnvironment = {
    getWorker(_moduleId: string, label: string) {
      if (label === "json") return new jsonWorker();
      if (label === "typescript" || label === "javascript") return new tsWorker();
      return new editorWorker();
    },
  };
  loader.config({ monaco });
  monacoConfigured = true;
}

interface CodeEditorPaneProps {
  language: CodeLanguageValue;
  value: string;
  readOnly?: boolean;
  onChange: (nextVal: string) => void;
  onClipboardTelemetry?: (kind: "paste" | "copy") => void;
  ariaLabel?: string;
}

export function CodeEditorPane({
  language,
  value,
  readOnly = false,
  onChange,
  onClipboardTelemetry,
  ariaLabel = "Round 2 Code Editor",
}: CodeEditorPaneProps) {
  const [accessibleMode, setAccessibleMode] = useState(!isBrowserWithWorker);
  const monacoLanguage = language === "javascript" ? "javascript" : language;

  return (
    <div
      className="overflow-hidden rounded-lg border border-border bg-surface"
      onPasteCapture={() => onClipboardTelemetry?.("paste")}
      onCopyCapture={() => onClipboardTelemetry?.("copy")}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-surface-muted px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <i className="bi bi-code-square text-primary" aria-hidden="true" />
          <span className="font-semibold text-ink">
            Monaco Editor · {language.toUpperCase()}
          </span>
        </div>
        {isBrowserWithWorker && (
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setAccessibleMode((prev) => !prev)}
          >
            {accessibleMode ? "Switch to Monaco View" : "Accessible Text Mode"}
          </Button>
        )}
      </div>

      {accessibleMode ? (
        <textarea
          aria-label={ariaLabel}
          rows={11}
          readOnly={readOnly}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className="w-full resize-y bg-surface p-3 font-mono text-xs text-ink focus:outline-none focus:ring-2 focus:ring-primary-border"
        />
      ) : (
        <div aria-label={ariaLabel}>
          <Editor
            height="280px"
            language={monacoLanguage}
            theme="vs"
            value={value}
            onChange={(nextVal) => onChange(nextVal ?? "")}
            options={{
              minimap: { enabled: false },
              fontSize: 13,
              readOnly,
              wordWrap: "on",
              scrollBeyondLastLine: false,
              automaticLayout: true,
              tabSize: 4,
            }}
          />
        </div>
      )}
    </div>
  );
}
