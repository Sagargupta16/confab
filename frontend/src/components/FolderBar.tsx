import { FolderOpen, X } from "lucide-react";
import { motion } from "motion/react";
import type { Member } from "../types";
import { Button } from "./Button";

type Props = {
  folder: string | null;
  /** Members in the chat whose model cannot open files. */
  blind: Member[];
  disabled: boolean;
  onPick: () => void;
  onRemove: () => void;
};

/** The row over the message box of a chat that works on code: which folder the models may read. */
export function FolderBar({ folder, blind, disabled, onPick, onRemove }: Props) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ type: "spring", stiffness: 420, damping: 32 }}
      className="mb-2"
    >
      <div className="flex items-center gap-2 text-xs text-text-tertiary">
        <FolderOpen aria-hidden size={15} className={`shrink-0 ${folder ? "text-app-blue" : ""}`} />
        {folder ? (
          // Cut on the left: the end of a path is the part that tells folders apart.
          <span
            title={folder}
            dir="rtl"
            className="figure min-w-0 flex-1 truncate text-left text-[11px] text-text-secondary"
          >
            <bdi>{folder}</bdi>
          </span>
        ) : (
          <span className="min-w-0 flex-1">Pick the folder the models may read.</span>
        )}
        <Button size="sm" variant={folder ? "ghost" : "secondary"} onClick={onPick} disabled={disabled}>
          {folder ? "Change" : "Pick folder"}
        </Button>
        {folder && (
          <Button
            size="sm"
            variant="ghost"
            onClick={onRemove}
            disabled={disabled}
            title="Close the folder"
            aria-label="Close the folder"
            className="px-0"
          >
            <X size={15} />
          </Button>
        )}
      </div>
      {folder && blind.length > 0 && (
        <p className="pt-1 text-xs leading-snug text-text-tertiary">
          {blind.map((member) => member.name).join(", ")} cannot open files and will only see what the others quote.
        </p>
      )}
    </motion.div>
  );
}
