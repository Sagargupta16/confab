import { motion } from "motion/react";
import { useEffect, useRef, type ReactNode } from "react";

type Props = {
  role: "dialog" | "alertdialog";
  labelledBy: string;
  describedBy: string;
  busy?: boolean;
  /** Escape or a click beside the panel. */
  onDismiss: () => void;
  /** The panel's width. */
  width: string;
  children: ReactNode;
};

const EASE = [0.16, 1, 0.3, 1] as const;

/** The house dialog: a native modal opened with showModal. Render it inside AnimatePresence, only while open. */
export function Modal({ role, labelledBy, describedBy, busy = false, onDismiss, width, children }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);

  // Mounted only while open: open on mount, give focus back to the opener on unmount.
  useEffect(() => {
    const node = dialog.current;
    if (!node) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!node.open) node.showModal();
    return () => {
      if (node.open) node.close();
      opener?.focus();
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      role={role}
      aria-labelledby={labelledBy}
      aria-describedby={describedBy}
      aria-busy={busy || undefined}
      onCancel={(event) => {
        event.preventDefault();
        onDismiss();
      }}
      onKeyDown={(event) => {
        // Escape ends the dialog only, not a drawer open behind it.
        if (event.key === "Escape") event.stopPropagation();
      }}
      className="confirm-dialog shell fixed inset-0 z-50 m-0 size-full max-h-none max-w-none items-center justify-center border-0 bg-transparent p-4 text-text-primary open:flex"
    >
      <motion.div
        aria-hidden
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0, transition: { duration: 0.15 } }}
        transition={{ duration: 0.25, ease: EASE }}
        onClick={onDismiss}
        className="absolute inset-0 bg-[var(--modal-backdrop)]"
      />
      <motion.div
        initial={{ opacity: 0, scale: 0.95, y: 10 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        exit={{ opacity: 0, scale: 0.95, y: 10, transition: { duration: 0.15, ease: EASE } }}
        transition={{ duration: 0.25, ease: EASE }}
        className={`relative w-full rounded-lg border border-[var(--hairline-2)] bg-surface-dropdown p-6 shadow-[var(--shadow-float)] ${width}`}
      >
        {children}
      </motion.div>
    </dialog>
  );
}
