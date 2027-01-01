import { AnimatePresence, motion } from "motion/react";
import { useId, useRef, useState } from "react";
import { ApiError } from "../client";
import { Button } from "./Button";
import { Modal } from "./Modal";

type Props = {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  /** Rejects to keep the dialog open with the reason; resolves to close it. */
  onConfirm: () => Promise<void>;
  onClose: () => void;
};

/** The house confirm, in place of the browser's own prompt. */
export function ConfirmDialog({ open, ...props }: Props) {
  return <AnimatePresence>{open && <Content {...props} />}</AnimatePresence>;
}

type Phase = { kind: "idle" } | { kind: "pending" } | { kind: "failed"; message: string };

function Content({ title, description, confirmLabel, onConfirm, onClose }: Omit<Props, "open">) {
  const titleId = useId();
  const descriptionId = useId();
  const [phase, setPhase] = useState<Phase>({ kind: "idle" });
  // Set at once, so a second click in the same tick (or during the exit) does nothing.
  const busy = useRef(false);

  function dismiss() {
    if (!busy.current) onClose();
  }

  async function accept() {
    if (busy.current) return;
    busy.current = true;
    setPhase({ kind: "pending" });
    try {
      await onConfirm();
    } catch (error) {
      busy.current = false;
      setPhase({
        kind: "failed",
        message: error instanceof ApiError ? error.detail : "Could not reach the server. Check the connection and try again.",
      });
      return;
    }
    busy.current = false;
    onClose();
  }

  return (
    <Modal
      role="alertdialog"
      labelledBy={titleId}
      describedBy={descriptionId}
      busy={phase.kind === "pending"}
      onDismiss={dismiss}
      width="max-w-md"
    >
      <h3 id={titleId} className="mb-2 text-lg font-semibold text-text-primary">
        {title}
      </h3>
      <p id={descriptionId} className="mb-6 text-sm leading-relaxed break-words text-text-tertiary">
        {description}
      </p>
      <AnimatePresence initial={false}>
        {phase.kind === "failed" && (
          <motion.p
            key="error"
            role="alert"
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.15 }}
            className="-mt-3 mb-6 text-sm text-app-red"
          >
            {phase.message}
          </motion.p>
        )}
      </AnimatePresence>
      <div className="flex justify-end gap-3">
        <Button variant="secondary" onClick={dismiss} disabled={phase.kind === "pending"} autoFocus>
          Cancel
        </Button>
        <Button variant="danger" onClick={() => void accept()} pending={phase.kind === "pending"}>
          {confirmLabel}
        </Button>
      </div>
    </Modal>
  );
}
