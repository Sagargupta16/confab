"""The code folder of a chat: what the models may read there, and the edits they propose.

Local mode only. The models get four tools: three read, and propose_change only drafts.
Nothing here runs a program, and nothing is written until apply(), which the page calls
when its owner presses Apply.
"""

from __future__ import annotations

import difflib
import hashlib
import ntpath
import os
import re
import sys
import time
import unicodedata
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

MAX_FILE = 400_000  # bytes, for reading and for a proposed file
MAX_LINES = 1_200  # one read_file call
READ_BUDGET = 200_000  # characters all tool results of one reply may add up to
MAX_LISTED = 400
MAX_HITS = 60
SEARCH_SECONDS = 8
MAX_DRAFTS = 20
TOLD_DIFF = 12_000  # characters of a waiting diff the other models are shown

# Not listed and not searched, because they drown the code; a path inside still opens.
NOISE = {
    "node_modules",
    "__pycache__",
    "venv",
    ".venv",
    ".next",
    ".nuxt",
    ".turbo",
    ".cache",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".idea",
    ".gradle",
    "dist",
    "build",
    "target",
    "coverage",
}
# Never opened, listed or written, whatever a model asks for.
PRIVATE_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".ssh",
    ".aws",
    ".azure",
    ".gnupg",
    ".kube",
    ".docker",
    ".gcloud",
    ".terraform",
}
PRIVATE_FILES = re.compile(
    r"""\.env.* | .+\.env
    | \.npmrc | \.yarnrc.* | \.netrc | _netrc | \.pypirc | \.pgpass | \.my\.cnf
    | \.git-credentials | \.htpasswd | \.s3cfg | \.vault-token | \.dockerconfigjson
    | \.mcp\.json | settings\.local\.json | local\.settings\.json
    | \.?credentials | .*(credential|secret).*\.(json|ya?ml|toml|ini|cfg|txt|csv)
    | .*service[-_]?account.*\.json
    | id_(rsa|dsa|ecdsa|ed25519).*
    | .*\.(pem|key|pfx|p12|ppk|jks|keystore|kdbx|tfvars)
    | .*\.tfvars\.json | .*\.tfstate(\..*)?""",
    re.VERBOSE | re.IGNORECASE,
)


class WorkspaceError(Exception):
    """A refusal in one line, written for the model or the page that gets to read it."""


# ---- the folder itself ----


def _same(one: Path, other: Path) -> bool:
    """One folder under two spellings: macOS keeps the letter case that was typed."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return one == other


def clean_folder(given: str) -> Path:
    """The folder as a full, link-free path, or a WorkspaceError with the reason.

    Too wide a folder would put keys and private files next to the code, so a drive, the
    home folder, anything above it and its hidden folders are refused.
    """
    text = given.strip().strip('"')
    # Opening a network path signs this user in to the machine it names.
    if text.replace("\\", "/").startswith("//"):
        raise WorkspaceError("Pick a folder on this computer, not on the network.")
    path = Path(text)
    if not path.is_absolute():
        raise WorkspaceError("Give the full path of the folder.")
    path = path.resolve()
    home = Path.home().resolve()
    if path.drive.startswith("\\\\"):
        raise WorkspaceError("Pick a folder on this computer, not on the network.")
    wide = [Path(path.anchor), home, *home.parents]
    if any(_same(path, folder) for folder in wide):
        raise WorkspaceError("That is too wide. Pick the folder of one project.")
    chain = [path, *path.parents]
    for below, folder in pairwise(chain):
        top = below.name.casefold()
        keys = {"appdata", "library"} if sys.platform == "darwin" else {"appdata"}
        if _same(folder, home) and (top.startswith(".") or top in keys):
            raise WorkspaceError("That folder can hold keys. Pick a project folder.")
    if any(part.casefold() in PRIVATE_DIRS for part in path.parts):
        raise WorkspaceError("That folder can hold keys. Pick a project folder.")
    return path


def open_folder(given: str) -> Path:
    root = clean_folder(given)
    if not root.is_dir():
        raise WorkspaceError("The folder of this chat is gone. Pick another one.")
    return root


def subfolders(given: str | None) -> dict:
    """One level of folders for the page's picker, starting at the home folder."""
    text = (given or "").strip().strip('"')
    if text.replace("\\", "/").startswith("//"):
        raise WorkspaceError("Pick a folder on this computer, not on the network.")
    path = Path(text) if text else Path.home()
    if not path.is_absolute():
        raise WorkspaceError("Give the full path of the folder.")
    path = path.resolve()
    try:
        with os.scandir(path) as entries:
            names = [
                entry.name
                for entry in entries
                if entry.is_dir(follow_symlinks=False)
                and not entry.is_junction()
                and entry.name[0] not in ".$"
            ]
    except OSError:
        raise WorkspaceError("That folder cannot be opened.") from None
    try:
        clean_folder(str(path))
        refusal = None
    except WorkspaceError as error:
        refusal = str(error)
    return {
        "path": str(path),
        "parent": None if path == Path(path.anchor) else str(path.parent),
        "folders": [
            {"name": name, "path": str(path / name)}
            for name in sorted(names, key=str.casefold)
        ],
        "places": [str(Path.home()), *(os.listdrives() if os.name == "nt" else ["/"])],
        "refusal": refusal,
    }


# ---- paths inside it ----


def _private(part: str) -> bool:
    return part.casefold() in PRIVATE_DIRS or PRIVATE_FILES.fullmatch(part) is not None


def _locate(root: Path, given: object) -> tuple[Path, str]:
    """A model's path as (real path, name inside the folder). Refuses every way out."""
    if not isinstance(given, str):
        raise WorkspaceError("path has to be text.")
    if _hidden(given):  # half a character would also stop resolve() on Linux
        raise WorkspaceError("That is not a path inside the folder.")
    parts = [
        p for p in given.strip().replace("\\", "/").split("/") if p not in ("", ".")
    ]
    path = root
    for part in parts:
        # isreserved: device names, wildcards, a trailing dot or space. A colon is a drive
        # or a second stream of a file.
        if part == ".." or ":" in part or ntpath.isreserved(part):
            raise WorkspaceError("That is not a path inside the folder.")
        if _private(part):
            raise WorkspaceError("That file is kept private. Work without it.")
        path = path / part
        if path.is_symlink() or path.is_junction():
            raise WorkspaceError("That path goes through a link, which is not opened.")
    # Windows has more than one name for a file (short names), so judge the real one too.
    real = path.resolve()
    if not real.is_relative_to(root):
        raise WorkspaceError("That is not a path inside the folder.")
    inside = real.relative_to(root)
    if any(_private(part) for part in inside.parts):
        raise WorkspaceError("That file is kept private. Work without it.")
    return real, inside.as_posix()


def _load(path: Path) -> tuple[bytes, str]:
    """A text file as (bytes, text with LF line ends)."""
    if not path.is_file():
        raise WorkspaceError("There is no such file.")
    try:
        if path.stat().st_size > MAX_FILE:
            raise WorkspaceError("That file is too big to open.")
        data = path.read_bytes()
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise WorkspaceError("That is not a text file.") from None
    except OSError:
        raise WorkspaceError("That file cannot be read.") from None
    if "\0" in text:
        raise WorkspaceError("That is not a text file.")
    return data, text.replace("\r\n", "\n")


def _walk(root: Path, start: Path) -> Iterator[tuple[str, list[Path]]]:
    """Each folder below start, nearest first, with the files a model may open."""
    waiting = deque([start])
    while waiting:
        folder = waiting.popleft()
        files = []
        try:
            with os.scandir(folder) as entries:
                found = sorted(entries, key=lambda entry: entry.name.casefold())
        except OSError:
            continue
        for entry in found:
            if entry.is_symlink() or entry.is_junction() or _private(entry.name):
                continue
            if entry.is_dir():
                if entry.name.casefold() not in NOISE:
                    waiting.append(Path(entry.path))
            else:
                files.append(Path(entry.path))
        yield folder.relative_to(root).as_posix(), files


# ---- the tools ----


def _tool(name: str, description: str, required: list[str], **fields: dict) -> dict:
    schema = {"type": "object", "properties": fields, "required": required}
    return {
        "toolSpec": {
            "name": name,
            "description": description,
            "inputSchema": {"json": schema},
        }
    }


_PATH = {"type": "string", "description": "Path inside the folder, such as src/app.py"}
_LINE = {"type": "integer"}

TOOLS = [
    _tool(
        "list_files",
        "List the files of the folder, or of one folder inside it. Build output, "
        "dependencies and private files are left out.",
        [],
        path={"type": "string", "description": "A folder inside it. Empty for all."},
    ),
    _tool(
        "read_file",
        "Read a text file. Every line starts with its number and a tab, which are not "
        "part of the file. Give start_line and end_line for a part of a long file.",
        ["path"],
        path=_PATH,
        start_line=_LINE,
        end_line=_LINE,
    ),
    _tool(
        "search",
        "Find the lines that contain a text, in any letter case. Plain text, no regex.",
        ["text"],
        text={"type": "string"},
        path={"type": "string", "description": "A folder or one file. Empty for all."},
    ),
    _tool(
        "propose_change",
        "Draft an edit for the human to apply or discard; it writes nothing. It replaces "
        "old_text, which has to occur exactly once in the file, with new_text. Leave "
        "old_text empty to create a new file. Call it once per edit.",
        ["path", "new_text"],
        path=_PATH,
        old_text={
            "type": "string",
            "description": "The exact text to replace, without line numbers.",
        },
        new_text={
            "type": "string",
            "description": "What stands there afterwards, without line numbers.",
        },
    ),
]


def _lines(text: str) -> list[str]:
    """Lines for a diff, with git's mark on a last line that has no line end."""
    lines = text.split("\n")
    if lines[-1]:
        lines[-1] += "\n\\ No newline at end of file"
    else:
        lines.pop()
    return lines


@dataclass
class _Draft:
    before: str | None  # None for a new file
    after: str
    sha: str | None


def _number(value: object, fallback: int) -> int:
    try:
        return int(value)  # type: ignore[call-overload]
    except TypeError, ValueError, OverflowError:
        return fallback


def _hidden(text: str) -> bool:
    """A character the diff would not show, such as a lone carriage return, which hides
    code behind a comment. The two joiners stay: emoji and Indian scripts need them."""
    return any(
        unicodedata.category(letter) in ("Cc", "Cf", "Cs", "Zl", "Zp")
        for letter in set(text) - set("\n\t\u200c\u200d")
    )


class Workspace:
    """The folder as one reply works with it: its tools, limits and drafted edits."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.left = READ_BUDGET
        self.drafts: dict[str, _Draft] = {}

    def call(self, name: str, given: dict) -> tuple[str, dict]:
        """Run one tool. Returns what the model reads and the step the page shows."""
        target = given.get("text") if name == "search" else given.get("path")
        # Half a character cannot be sent to the page.
        target = str(target or "")[:200].encode("utf-8", "replace").decode()
        step = {"tool": name, "target": target, "ok": True}
        try:
            if self.left <= 0 and name != "propose_change":
                raise WorkspaceError(
                    "The reading limit of this reply is used up. Answer with what you have."
                )
            if name == "list_files":
                result = self._list(given)
            elif name == "read_file":
                result = self._read(given)
            elif name == "search":
                result = self._search(given)
            elif name == "propose_change":
                result = self._propose(given)
            else:
                raise WorkspaceError("There is no such tool.")
        except WorkspaceError as error:
            step["ok"] = False
            return str(error), step
        if name != "propose_change" and len(result) > self.left:
            result = f"{result[: self.left]}\n(cut: the reading limit is reached)"
        self.left -= len(result)
        return result, step

    def _folder(self, given: dict) -> Path:
        path, _ = _locate(self.root, given.get("path") or "")
        if not path.is_dir():
            raise WorkspaceError(
                "There is no such folder. Leave path empty for the top."
            )
        return path

    def _list(self, given: dict) -> str:
        names: list[str] = []
        for folder, files in _walk(self.root, self._folder(given)):
            for file in files:
                if len(names) >= MAX_LISTED:
                    names.append(
                        f"(there are more files, from {folder}/ on. List one folder or "
                        "search.)"
                    )
                    return "\n".join(names)
                names.append(file.relative_to(self.root).as_posix())
        return "\n".join(names) or "(no files)"

    def _read(self, given: dict) -> str:
        path, name = _locate(self.root, given.get("path"))
        draft = self.drafts.get(name)
        lines = (draft.after if draft else _load(path)[1]).split("\n")
        start = max(_number(given.get("start_line"), 1), 1)
        end = min(_number(given.get("end_line"), len(lines)), len(lines))
        if end < 1:  # 0 or -1 is how some models say "to the end"
            end = len(lines)
        if start > len(lines):
            raise WorkspaceError(f"The file has {len(lines)} lines.")
        if end < start:
            raise WorkspaceError("end_line is before start_line.")
        last = min(end, start + MAX_LINES - 1)
        out, size = [], 0
        for number in range(start, last + 1):
            line = f"{number}\t{lines[number - 1]}"
            size += len(line) + 1
            if size > self.left and out:
                last = number - 1
                break
            out.append(line[: self.left])
        if last < end:
            out.append(f"(lines {last + 1} to {len(lines)} not shown)")
        return "\n".join(out)

    def _search(self, given: dict) -> str:
        wanted = given.get("text")
        if not isinstance(wanted, str) or not wanted.strip():
            raise WorkspaceError("text has to say what to look for.")
        wanted = wanted.casefold()
        until = time.monotonic() + SEARCH_SECONDS
        hits: list[str] = []
        start, _ = _locate(self.root, given.get("path") or "")
        places = (
            [("", [start])]
            if start.is_file()
            else _walk(self.root, self._folder(given))
        )
        for _, files in places:
            for file in files:
                if time.monotonic() > until:
                    hits.append("(out of time: search one folder)")
                    return "\n".join(hits)
                try:
                    text = _load(file)[1]
                except WorkspaceError:
                    continue
                name = file.relative_to(self.root).as_posix()
                for number, line in enumerate(text.split("\n"), 1):
                    if wanted not in line.casefold():
                        continue
                    if len(hits) >= MAX_HITS:
                        hits.append("(more lines match: search one folder)")
                        return "\n".join(hits)
                    hits.append(f"{name}:{number}: {line.strip()[:200]}")
        return "\n".join(hits) or "(no line contains it)"

    def _propose(self, given: dict) -> str:
        path, name = _locate(self.root, given.get("path"))
        old = given.get("old_text") or ""
        new = given.get("new_text")
        if not isinstance(old, str) or not isinstance(new, str):
            raise WorkspaceError("old_text and new_text have to be text.")
        old, new = old.replace("\r\n", "\n"), new.replace("\r\n", "\n")
        if _hidden(new) or _hidden(name):
            raise WorkspaceError(
                "There is a character in it that the human could not see. Leave it out."
            )
        draft = self.drafts.get(name)
        if draft is None:
            for other in self.drafts:
                if other.casefold() == name.casefold():
                    raise WorkspaceError(f"That is {other} in other letters.")
            if len(self.drafts) >= MAX_DRAFTS:
                raise WorkspaceError(f"One reply can change {MAX_DRAFTS} files.")
            if path.exists():
                data, text = _load(path)
                if 0 < data.count(b"\r\n") < data.count(b"\n"):
                    raise WorkspaceError("That file mixes line ends. Leave it alone.")
                draft = _Draft(text, text, hashlib.sha256(data).hexdigest())
            else:
                draft = _Draft(None, "", None)
        if old:
            count = draft.after.count(old)
            if count == 0 and name in self.drafts:
                raise WorkspaceError(
                    "old_text is not in the file as you drafted it so far. Read it again."
                )
            if count != 1:
                raise WorkspaceError(
                    "old_text is not in the file. Copy it exactly, without line numbers."
                    if count == 0
                    else f"old_text is in the file {count} times. Give more of the text "
                    "around it."
                )
            after = draft.after.replace(old, new)
        elif draft.after:
            raise WorkspaceError("That file exists. Give the old_text to replace.")
        else:
            after = new
        if len(after.encode("utf-8")) > MAX_FILE:
            raise WorkspaceError("The file would be too big.")
        draft.after = after
        self.drafts[name] = draft
        return "Drafted. The human sees the diff and applies or discards it."

    def changes(self) -> dict | None:
        """Everything drafted in this reply, as it is saved with the message."""
        files = []
        for name, draft in self.drafts.items():
            if draft.after == draft.before:
                continue
            before = _lines(draft.before or "")
            lines = list(
                difflib.unified_diff(before, _lines(draft.after), lineterm="", n=3)
            )[2:]
            files.append(
                {
                    "path": name,
                    "kind": "create" if draft.before is None else "edit",
                    "diff": "\n".join(lines),
                    "added": sum(line.startswith("+") for line in lines),
                    "removed": sum(line.startswith("-") for line in lines),
                    "after": draft.after,
                    "sha": draft.sha,
                }
            )
        if not files:
            return None
        return {"folder": str(self.root), "status": "open", "files": files}


# ---- a saved proposal ----


def public(changes: dict | None) -> dict | None:
    """What the page gets: the diff of every file, without the full text behind it."""
    if not changes:
        return None
    shown = ("path", "kind", "diff", "added", "removed")
    return {
        "status": changes["status"],
        "files": [{key: file[key] for key in shown} for file in changes["files"]],
    }


def told(changes: dict, author: str, human_name: str) -> str:
    """What the models in the room are told about a proposal."""
    names = ", ".join(file["path"] for file in changes["files"])
    names = f'{names} in the folder "{Path(changes["folder"]).name}"'
    if changes["status"] != "open":
        end = (
            "The files hold it now."
            if changes["status"] == "applied"
            else "The files are unchanged."
        )
        return (
            f"{human_name} {changes['status']} the change {author} proposed to "
            f"{names}. {end}"
        )
    diff = "\n".join(f"{file['path']}\n{file['diff']}" for file in changes["files"])
    if len(diff) > TOLD_DIFF:
        diff = f"{diff[:TOLD_DIFF]}\n(the rest is cut)"
    return (
        f"{author} proposed this change to {names}. It is not applied yet, so the files "
        f"do not hold it:\n{diff}"
    )


def apply(changes: dict) -> None:
    """Write a proposal. All of it or nothing, and only onto the files it was made from."""
    root = open_folder(changes["folder"])
    ready: list[tuple[Path, bytes | None, bytes]] = []
    for file in changes["files"]:
        path, name = _locate(root, file["path"])
        text = file["after"]
        if file["kind"] == "create":
            if path.exists():
                raise WorkspaceError(f"{name} exists now. Ask for the change again.")
            ready.append((path, None, text.encode("utf-8")))
            continue
        now, _ = _load(path)
        if hashlib.sha256(now).hexdigest() != file["sha"]:
            raise WorkspaceError(
                f"{name} changed after this was proposed. Ask for the change again."
            )
        if b"\r\n" in now:
            text = text.replace("\n", "\r\n")
        ready.append((path, now, text.encode("utf-8")))

    written: list[tuple[Path, bytes | None]] = []
    try:
        for path, before, data in ready:
            path.parent.mkdir(parents=True, exist_ok=True)
            written.append((path, before))
            path.write_bytes(data)
    except OSError:
        for path, before in written:
            try:
                if before is None:
                    path.unlink(missing_ok=True)
                else:
                    path.write_bytes(before)
            except OSError:
                continue  # the file that could not be written cannot be put back either
        raise WorkspaceError("A file could not be written, so none was.") from None
