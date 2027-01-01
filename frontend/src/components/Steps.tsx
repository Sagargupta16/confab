import { ChevronRight, FilePen, FileText, Folder, Search, type LucideIcon } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import type { Step } from "../wire";

const KINDS: Record<string, { icon: LucideIcon; doing: string; done: (count: number) => string }> = {
  read_file: { icon: FileText, doing: "Reading", done: (count) => `${count} ${count === 1 ? "file" : "files"} read` },
  search: { icon: Search, doing: "Searching for", done: (count) => `${count} ${count === 1 ? "search" : "searches"}` },
  list_files: { icon: Folder, doing: "Listing", done: (count) => `${count} ${count === 1 ? "listing" : "listings"}` },
  propose_change: { icon: FilePen, doing: "Editing", done: (count) => `${count} ${count === 1 ? "edit" : "edits"}` },
};

function Line({ step }: { step: Step }) {
  const kind = KINDS[step.tool];
  const Icon = kind?.icon ?? FileText;
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      <Icon aria-hidden size={12} className="shrink-0" />
      <span className="shrink-0">{kind?.doing ?? step.tool}</span>
      <span className="figure min-w-0 truncate text-text-secondary">{step.target || "the folder"}</span>
      {!step.ok && <span className="shrink-0">(failed)</span>}
    </span>
  );
}

/** What a reply opened in the folder: the running call while it streams, then one line that unfolds. */
export function Steps({ steps, streaming }: { steps: Step[]; streaming: boolean }) {
  if (streaming) {
    const last = steps[steps.length - 1];
    return (
      <div className="relative mb-1.5 h-5 overflow-hidden text-xs text-text-tertiary">
        <AnimatePresence mode="popLayout" initial={false}>
          <motion.div
            key={steps.length}
            initial={{ y: 12, opacity: 0 }}
            animate={{ y: 0, opacity: 1 }}
            exit={{ y: -12, opacity: 0 }}
            transition={{ type: "spring", stiffness: 460, damping: 34 }}
          >
            <Line step={last} />
          </motion.div>
        </AnimatePresence>
      </div>
    );
  }
  const counts = Object.entries(KINDS)
    .map(([tool, kind]) => [kind, steps.filter((step) => step.tool === tool && step.ok).length] as const)
    .filter(([, count]) => count > 0)
    .map(([kind, count]) => kind.done(count));
  return (
    <details className="group mb-1.5 text-xs text-text-tertiary">
      <summary className="inline-flex min-h-6 cursor-pointer list-none items-center gap-1 rounded transition-colors hover-fine:text-text-primary">
        <ChevronRight aria-hidden size={12} className="shrink-0 transition-transform group-open:rotate-90" />
        {counts.join(" \u00b7 ") || "nothing opened"}
      </summary>
      <ul className="my-0! list-none! space-y-1 pt-1 pl-4!">
        {steps.map((step, index) => (
          <li key={index}>
            <Line step={step} />
          </li>
        ))}
      </ul>
    </details>
  );
}
