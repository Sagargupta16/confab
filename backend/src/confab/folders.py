"""Local mode's folder routes: the picker, and Apply or Discard on a proposed change.

main.py adds them only in local mode, behind its loopback checks. The hosted confab has
no route that touches a folder.
"""

from __future__ import annotations

from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .chats import Db, api_message, owned_chat
from .deps import CurrentUser
from .models import Message
from .workspace import WorkspaceError, apply, subfolders

router = APIRouter()
# One decision at a time: two tabs, or two cards for one file, would overwrite each other.
_deciding = Lock()


class Decision(BaseModel):
    action: Literal["apply", "discard"]


@router.get("/api/folders")
def list_folders(_user: CurrentUser, path: str | None = None) -> dict:
    try:
        return subfolders(path)
    except WorkspaceError as error:
        raise HTTPException(422, str(error)) from None


@router.post("/api/chats/{chat_id}/messages/{message_id}/changes")
def decide(
    chat_id: str, message_id: str, body: Decision, user: CurrentUser, session: Db
) -> dict:
    chat = owned_chat(session, user.id, chat_id)
    with _deciding:
        row = session.get(Message, message_id)
        if row is None or row.chat_id != chat.id or not row.changes:
            raise HTTPException(404, "No such change.")
        if row.changes["status"] != "open":
            raise HTTPException(
                409, f"This change was already {row.changes['status']}."
            )
        status = "discarded"
        if body.action == "apply":
            try:
                apply(row.changes)
            except WorkspaceError as error:
                raise HTTPException(409, str(error)) from None
            status = "applied"
        row.changes = {**row.changes, "status": status}
        session.commit()
    return api_message(row)
