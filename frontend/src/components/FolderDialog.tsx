import { CornerLeftUp, Folder } from "lucide-react";
import { AnimatePresence } from "motion/react";
import { useEffect, useId, useRef, useState } from "react";
import { ApiError, getFolders } from "../client";
import type { FolderPage } from "../wire";
import { Button } from "./Button";
import { Modal } from "./Modal";

type Props = { open: boolean; start: string | null; onPick: (path: string) => void; onClose: () => void };

/** Picks the code folder. The page cannot see this computer's folders, so the local server lists them. */
export function FolderDialog({ open, ...props }: Props) {
  return <AnimatePresence>{open && <Content {...props} />}</AnimatePresence>;
}

const ROW =
  "flex min-h-11 w-full items-center gap-2.5 rounded-md px-2.5 text-left text-sm text-text-secondary transition-colors hover-fine:bg-[var(--overlay-2)] hover-fine:text-text-primary lg:pointer-fine:min-h-9";

function Content({ start, onPick, onClose }: Omit<Props, "open">) {
  const titleId = useId();
  const noteId = useId();
  const [page, setPage] = useState<FolderPage | null>(null);
  const [typed, setTyped] = useState(start ?? "");
  const [failed, setFailed] = useState("");
  const list = useRef<HTMLUListElement>(null);
  // The newest request wins when two clicks overlap.
  const turn = useRef(0);

  async function go(path: string | null) {
    const mine = ++turn.current;
    try {
      const next = await getFolders(path);
      if (mine !== turn.current) return;
      setPage(next);
      setTyped(next.path);
      setFailed("");
      list.current?.scrollTo({ top: 0 });
    } catch (error) {
      if (mine !== turn.current) return;
      setFailed(error instanceof ApiError ? error.detail : "Could not reach the server. Try again.");
      // A saved folder that is gone: start from the home folder instead of an empty list.
      if (path !== null && page === null) void getFolders(null).then(setPage, () => undefined);
    }
  }

  useEffect(() => void go(start), []);

  // What is typed but not opened yet is not what the button would use.
  const moved = page !== null && typed.trim() !== page.path;
  const note = failed || page?.refusal || "";

  return (
    <Modal role="dialog" labelledBy={titleId} describedBy={noteId} onDismiss={onClose} width="max-w-lg">
      <h3 id={titleId} className="mb-2 text-lg font-semibold">
        Pick a folder
      </h3>
      <p id={noteId} className="mb-4 text-sm leading-relaxed text-text-tertiary">
        The models can read the text files in it. Key files, .env files and .git stay closed to them. What they read
        goes to Amazon Bedrock.
      </p>
      <form
        className="mb-3 flex gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void go(typed.trim() || null);
        }}
      >
        <input
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          aria-label="Folder path"
          spellCheck={false}
          autoComplete="off"
          className="control figure h-11 min-w-0 flex-1 rounded-md px-3 text-base text-text-primary outline-none lg:text-xs lg:pointer-fine:h-9"
        />
        <Button type="submit">Open</Button>
      </form>
      <div className="mb-2 flex flex-wrap gap-1.5">
        {page?.places.map((place, index) => (
          <Button key={place} size="sm" onClick={() => void go(place)}>
            {index === 0 ? "Home" : place}
          </Button>
        ))}
      </div>
      <ul
        ref={list}
        className="h-[min(18rem,38dvh)] overflow-y-auto rounded-md border border-[var(--hairline-2)] bg-background p-1"
      >
        {page?.parent && (
          <li>
            <button type="button" className={ROW} onClick={() => void go(page.parent)}>
              <CornerLeftUp aria-hidden size={15} className="shrink-0 text-text-tertiary" />
              Up one folder
            </button>
          </li>
        )}
        {page?.folders.map((folder) => (
          <li key={folder.path}>
            <button type="button" className={ROW} onClick={() => void go(folder.path)}>
              <Folder aria-hidden size={15} className="shrink-0 text-app-blue" />
              <span className="min-w-0 truncate">{folder.name}</span>
            </button>
          </li>
        ))}
        {page?.folders.length === 0 && <li className="px-2.5 py-2 text-sm text-text-tertiary">No folders in here.</li>}
      </ul>
      <p role="status" className={`min-h-10 pt-2.5 text-sm ${failed ? "text-app-red" : "text-text-tertiary"}`}>
        {note}
      </p>
      <div className="flex justify-end gap-3">
        <Button onClick={onClose}>Cancel</Button>
        <Button
          variant="primary"
          disabled={!page || page.refusal !== null || moved}
          onClick={() => page && onPick(page.path)}
        >
          Use this folder
        </Button>
      </div>
    </Modal>
  );
}
