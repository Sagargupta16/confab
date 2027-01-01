"""Streaming calls to the Bedrock Converse API, one request shape for every model."""

import base64
import json
import logging
import os
import re
import sys
from collections.abc import Iterator
from functools import cache

import boto3
from botocore.config import Config

from .roster import Model

log = logging.getLogger("uvicorn.error")

TOKEN_VARIABLE = "AWS_BEARER_TOKEN_BEDROCK"
REGION = (
    os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
)


def _windows_user_variable(name: str) -> str | None:
    """A variable from the Windows user environment, or None. Never logged."""
    if sys.platform != "win32":
        return None
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            return winreg.QueryValueEx(key, name)[0] or None
    except OSError:
        return None


def _ensure_token() -> None:
    # boto3 switches to bearer auth whenever the variable exists, even when it is
    # empty. A parent process that does not pass the user's key on (the Claude
    # desktop app, for one) leaves it missing, so read the user environment first
    # and otherwise drop the variable so the normal credential chain can answer.
    if os.environ.get(TOKEN_VARIABLE, "").strip():
        return
    token = _windows_user_variable(TOKEN_VARIABLE)
    if token:
        os.environ[TOKEN_VARIABLE] = token
    else:
        os.environ.pop(TOKEN_VARIABLE, None)


class ImageError(Exception):
    """The image call went through but gave no picture."""


class ImageRefused(ImageError):
    pass


class ImageMissing(ImageError):
    pass


@cache
def _client(region: str):
    _ensure_token()
    return boto3.client(
        "bedrock-runtime",
        region_name=region,
        config=Config(
            read_timeout=300, retries={"max_attempts": 2, "mode": "standard"}
        ),
    )


# The blocks of a turn by their index and kind. The kind is in the key so that a model
# that sends its reasoning and its text under one index still gives two blocks.
Blocks = dict[tuple[int, int], dict]
REASONING, TEXT, TOOL = range(3)


def _block(blocks: Blocks, index: int, delta: dict) -> None:
    """Add one streamed delta to the content block it belongs to."""
    if "text" in delta:
        blocks.setdefault((index, TEXT), {"text": ""})["text"] += delta["text"]
    elif "toolUse" in delta:
        blocks[index, TOOL]["toolUse"]["input"] += delta["toolUse"]["input"]
    elif "reasoningContent" in delta:
        piece = delta["reasoningContent"]
        block = blocks.setdefault((index, REASONING), {"reasoningContent": {}})
        block = block["reasoningContent"]
        if "redactedContent" in piece:
            block["redactedContent"] = (
                block.get("redactedContent", b"") + piece["redactedContent"]
            )
        else:
            thought = block.setdefault("reasoningText", {"text": ""})
            thought["text"] += piece.get("text", "")
            if "signature" in piece:
                thought["signature"] = thought.get("signature", "") + piece["signature"]


def _content(blocks: Blocks) -> list[dict]:
    """The finished blocks as they go back to the model with the tool results.

    Signed or redacted reasoning has to go back unchanged; unsigned reasoning is left
    out, because some models refuse it. Bedrock refuses a blank text block.
    """
    content = []
    for _, block in sorted(blocks.items()):
        if "reasoningContent" in block:
            reasoning = block["reasoningContent"]
            signed = "signature" in reasoning.get("reasoningText", {})
            if not signed and "redactedContent" not in reasoning:
                continue
        elif "text" in block and not block["text"].strip():
            continue
        elif "toolUse" in block:
            call = block["toolUse"]
            try:
                given = json.loads(call["input"] or "{}")
            except ValueError:
                given = None
            # Bedrock takes only an object back; the caller answers {} with what is missing.
            call["input"] = given if isinstance(given, dict) else {}
        content.append(block)
    return content


def stream_reply(
    model: Model, system: str, messages: list[dict], tools: list[dict] | None = None
) -> Iterator[dict]:
    """Yield {"delta": text} and {"tick": True} pieces, then one {"usage", "stop", "content"}.

    A tick stands for a delta with no text (a reasoning model thinking, or a tool call
    being written), so the caller can check for Stop while nothing is shown. content is
    the whole turn as Converse blocks; when stop is "tool_use" the caller runs the tools
    in it and calls again. Closing this generator closes the stream.
    """
    inference: dict = {"maxTokens": model.max_tokens}
    if model.temperature:
        inference["temperature"] = 0.7
    request: dict = {
        "modelId": model.id,
        "system": [{"text": system}],
        "messages": messages,
        "inferenceConfig": inference,
    }
    if tools:
        request["toolConfig"] = {"tools": tools}
    response = _client(model.region or REGION).converse_stream(**request)
    usage: dict = {}
    stop = ""
    blocks: Blocks = {}
    stream = response["stream"]
    try:
        for event in stream:
            if "contentBlockStart" in event:
                start = event["contentBlockStart"]
                if "toolUse" in start["start"]:
                    call = start["start"]["toolUse"]
                    # GPT-OSS can add its own marks to the name, and Bedrock then refuses
                    # the turn when it goes back.
                    name = re.match(r"[\w-]{0,64}", call["name"], re.ASCII)
                    blocks[start["contentBlockIndex"], TOOL] = {
                        "toolUse": {
                            "toolUseId": call["toolUseId"],
                            "name": (name and name[0]) or "unknown",
                            "input": "",
                        }
                    }
            elif "contentBlockDelta" in event:
                piece = event["contentBlockDelta"]
                _block(blocks, piece["contentBlockIndex"], piece["delta"])
                # Reasoning models also send reasoningContent deltas; only text is shown.
                text = piece["delta"].get("text")
                yield {"delta": text} if text else {"tick": True}
            elif "messageStop" in event:
                stop = event["messageStop"].get("stopReason", "")
            elif "metadata" in event:
                usage = event["metadata"].get("usage", {})
    finally:
        stream.close()
    yield {
        "usage": {
            "in": usage.get("inputTokens", 0),
            "out": usage.get("outputTokens", 0),
        },
        "stop": stop,
        "content": _content(blocks),
    }


def generate_image(model: Model, prompt: str) -> bytes:
    """One PNG from a Stability model through InvokeModel, in the model's own region."""
    body: dict = {"prompt": prompt, "aspect_ratio": "1:1", "output_format": "png"}
    # SD 3.5 needs the mode field; Ultra and Core reject it.
    if model.id.startswith("stability.sd3"):
        body["mode"] = "text-to-image"
    response = _client(model.region or REGION).invoke_model(
        modelId=model.id,
        body=json.dumps(body),
        contentType="application/json",
        accept="application/json",
    )
    result = json.loads(response["body"].read())
    reasons = [reason for reason in result.get("finish_reasons") or [] if reason]
    if reasons:
        log.warning("image model %s finished with %s", model.id, reasons)
        raise ImageRefused
    images = result.get("images") or []
    if not images:
        raise ImageMissing
    return base64.b64decode(images[0])
