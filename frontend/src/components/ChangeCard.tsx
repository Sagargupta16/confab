import { Check, FilePen, X } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { ApiError } from "../client";
import type { Changes, FileChange } from "../wire";
import { Button } from "./Button";

type Action = "apply" | "discard";
type Props = { changes: Changes; onDecide: (action: Action) => Promise<void> };

function lineClass(line: string): string {
  if (line.startsWith("+")) return "bg-app-green/10 text-app-green";
  if (line.startsWith("-")) return "bg-app-red/10 text-app-red";
  if (line.startsWith("@@")) return "text-text-quaternary";
  return "text-text-tertiary";
}

function Counts({ added, removed }: { added: number; removed: number }) {
  return (
    <span className="figure shrink-0 text-[11px]">
      <span className="text-app-green">+{added}</span> <span className="text-app-red">-{removed}</span>
    </span>
  );
}

/** The whole diff, always: it is what Apply writes. A long one scrolls; a long line wraps, so nothing hides at its end. */
function File({ file }: { file: FileChange }) {
  return (
    <section className="border-t border-[var(--hairline-2)]">
      <h4 className="flex items-center gap-2 px-3 py-2">
        <span className="figure min-w-0 flex-1 text-xs break-all text-text-primary">{file.path}</span>
        {file.kind === "create" && <span className="meta shrink-0">new</span>}
        <Counts added={file.added} removed={file.removed} />
      </h4>
      <div tabIndex={0} aria-label={`Diff of ${file.path}`} className="max-h-96 overflow-y-auto bg-canvas-outer py-2">
        <pre className="text-xs leading-5 wrap-anywhere whitespace-break-spaces">
          {file.diff.split("\n").map((line, index) => (
            <span key={index} className={`block px-3 ${lineClass(line)}`}>
              {line || " "}
            </span>
          ))}
        </pre>
      </div>
    </section>
  );
}

/** A change a model proposes. It is written to the folder only from the Apply button here. */
export function ChangeCard({ changes, onDecide }: Props) {
  const [pending, setPending] = useState<Action | null>(null);
  const [failed, setFailed] = useState("");
  const { status, files } = changes;

  async function decide(action: Action) {
    setPending(action);
    setFailed("");
    try {
      await onDecide(action);
    } catch (error) {
      setFailed(error instanceof ApiError ? error.detail : "Could not reach the server. Reload to see whether it was applied.");
    }
    setPending(null);
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 380, damping: 30 }}
      className="mt-2 overflow-hidden rounded-lg border border-[var(--hairline-3)] bg-surface-2 text-left"
    >
      <header className="flex items-center gap-2 px-3 py-2.5 text-sm">
        <FilePen aria-hidden size={15} className="shrink-0 text-app-blue" />
        <span className="min-w-0 flex-1 font-medium text-text-primary">
          Proposed change to {files.length === 1 ? "1 file" : `${files.length} files`}
        </span>
        <Counts
          added={files.reduce((sum, file) => sum + file.added, 0)}
          removed={files.reduce((sum, file) => sum + file.removed, 0)}
        />
      </header>
      {files.map((file) => (
        <File key={file.path} file={file} />
      ))}
      <footer className="flex min-h-14 flex-wrap items-center gap-2 border-t border-[var(--hairline-2)] px-3 py-2">
        {status === "open" ? (
          <>
            <Button
              variant="primary"
              icon={<Check aria-hidden size={15} />}
              pending={pending === "apply"}
              disabled={pending !== null}
              onClick={() => void decide("apply")}
            >
              Apply
            </Button>
            <Button
              variant="ghost"
              pending={pending === "discard"}
              disabled={pending !== null}
              onClick={() => void decide("discard")}
            >
              Discard
            </Button>
            <span role="status" className={`min-w-0 flex-1 text-xs ${failed ? "text-app-red" : "text-text-tertiary"}`}>
              {failed || "Nothing is written yet."}
            </span>
          </>
        ) : (
          <motion.span
            key={status}
            role="status"
            initial={{ opacity: 0, scale: 0.9 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ type: "spring", stiffness: 500, damping: 28 }}
            className={`flex items-center gap-1.5 text-sm ${status === "applied" ? "text-app-green" : "text-text-tertiary"}`}
          >
            {status === "applied" ? <Check aria-hidden size={15} /> : <X aria-hidden size={15} />}
            {status === "applied" ? "Applied to the folder" : "Discarded"}
          </motion.span>
        )}
      </footer>
    </motion.div>
  );
}
