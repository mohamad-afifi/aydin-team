"""Backend-only OpenAI integration for suggested customer ticket replies."""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class DraftReplyError(Exception):
    """A safe, user-displayable error while generating a draft reply."""


def generate_draft(ticket: dict, comments: list[dict], api_key: str, model: str) -> str:
    """Request a JSON-formatted reply draft. This function never sends a reply."""
    if not api_key:
        raise DraftReplyError(
            "AI drafting is not configured. Ask an administrator to add the API key, or write your reply manually."
        )

    context = {
        "description": ticket["description"],
        "public_conversation": [item["body"] for item in comments],
    }
    payload = {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Write a concise, empathetic customer support reply using only the supplied ticket description "
                    "and public conversation. Match the customer's language. Do not invent actions, policies, "
                    "timelines, or facts. Return only a JSON object with one string field named draft."
                ),
            },
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ],
    }
    request = Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise DraftReplyError("We couldn't generate a draft right now. Please write your reply manually.") from exc

    try:
        content = result["choices"][0]["message"]["content"]
        draft = json.loads(content)["draft"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise DraftReplyError("The AI returned an invalid draft. Please write your reply manually.") from exc
    if not isinstance(draft, str) or not draft.strip():
        raise DraftReplyError("The AI returned an empty draft. Please write your reply manually.")
    return draft.strip()
