"""AI-assisted title, description and tag suggestions (Anthropic API or Ollama)."""
import json
import logging
import re

import requests
from flask import current_app

from app.utils import MAX_TAGS_CHARS, parse_tags

log = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"


class AIError(Exception):
    """Raised with a user-friendly message when generation is not possible."""


def _provider() -> str:
    return "ollama" if current_app.config.get("AI_PROVIDER", "").lower() == "ollama" else "anthropic"


def is_configured() -> bool:
    if _provider() == "ollama":
        return True
    return bool(current_app.config.get("ANTHROPIC_API_KEY"))


def _build_prompt(context: dict) -> str:
    lines = [
        "You write YouTube metadata for a product marketing video.",
        "Use only the product details below; do not invent specs, prices or claims.",
        "Return ONLY a JSON object with exactly these keys:",
        '  "title": string, max 100 characters, catchy and clear, no clickbait or ALL CAPS,',
        '  "description": string, 80-250 words, first two lines are the hook, '
        "plain text, ends with a short call to action,",
        '  "tags": array of 8-15 short relevant keyword strings.',
        "",
        "<product_details>",
    ]
    labels = (("project_name", "Project"), ("product_title", "Product"),
              ("project_description", "Description"), ("project_tags", "Keywords"),
              ("filename", "Video file name"), ("current_title", "Draft title"),
              ("current_description", "Draft description"))
    for key, label in labels:
        value = (context.get(key) or "").strip()
        if value:
            lines.append(f"{label}: {value[:2000]}")
    lines.append("</product_details>")
    return "\n".join(lines)


def _extract_json(text: str) -> dict:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise AIError("The AI response could not be understood. Please try again.")
    try:
        return json.loads(match.group(0))
    except ValueError as exc:
        raise AIError("The AI response could not be understood. Please try again.") from exc


def _call_ollama(prompt: str) -> str:
    cfg = current_app.config
    headers = {"content-type": "application/json"}
    if cfg.get("OLLAMA_API_KEY"):  # needed for Ollama Cloud (https://ollama.com)
        headers["Authorization"] = f"Bearer {cfg['OLLAMA_API_KEY']}"
    url = cfg["OLLAMA_URL"].rstrip("/") + "/api/chat"
    try:
        response = requests.post(
            url, headers=headers, timeout=120,
            json={"model": cfg["OLLAMA_MODEL"], "stream": False, "format": "json",
                  "messages": [{"role": "user", "content": prompt}]})
    except requests.RequestException as exc:
        log.warning("Ollama request failed: %s", exc)
        raise AIError("Could not reach Ollama. Is it running and is OLLAMA_URL correct?") from exc
    if response.status_code != 200:
        log.warning("Ollama returned %s: %s", response.status_code, response.text[:300])
        if response.status_code in (401, 403):
            raise AIError("Ollama rejected the API key. Check OLLAMA_API_KEY.")
        if response.status_code == 404:
            raise AIError(f"Ollama model '{cfg['OLLAMA_MODEL']}' not found. Run: ollama pull {cfg['OLLAMA_MODEL']}")
        raise AIError("Ollama returned an error. Please try again.")
    return response.json().get("message", {}).get("content", "")


def _call_anthropic(prompt: str) -> str:
    cfg = current_app.config
    if not cfg.get("ANTHROPIC_API_KEY"):
        raise AIError("AI generation is not configured. Set ANTHROPIC_API_KEY on the server.")
    try:
        response = requests.post(
            API_URL,
            headers={"x-api-key": cfg["ANTHROPIC_API_KEY"],
                     "anthropic-version": API_VERSION,
                     "content-type": "application/json"},
            json={"model": cfg["ANTHROPIC_MODEL"], "max_tokens": 1200,
                  "messages": [{"role": "user", "content": prompt}]},
            timeout=45,
        )
    except requests.RequestException as exc:
        log.warning("AI request failed: %s", exc)
        raise AIError("Could not reach the AI service. Check your connection and try again.") from exc

    if response.status_code != 200:
        log.warning("AI service returned %s: %s", response.status_code, response.text[:300])
        if response.status_code in (401, 403):
            raise AIError("The AI API key was rejected. Check ANTHROPIC_API_KEY.")
        if response.status_code == 429:
            raise AIError("The AI service is rate limited. Wait a moment and try again.")
        raise AIError("The AI service returned an error. Please try again.")
    blocks = response.json().get("content", [])
    return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")


def generate_metadata(context: dict) -> dict:
    """Return {"title", "description", "tags"} for the given product context."""
    prompt = _build_prompt(context)
    text = _call_ollama(prompt) if _provider() == "ollama" else _call_anthropic(prompt)
    data = _extract_json(text)

    title = str(data.get("title", "")).strip().strip('"')[:100]
    description = str(data.get("description", "")).strip()[:5000]
    raw_tags = data.get("tags", [])
    if isinstance(raw_tags, str):
        raw_tags = raw_tags.split(",")
    tags = ", ".join(parse_tags(",".join(str(t).replace(",", " ") for t in raw_tags)))
    if not title:
        raise AIError("The AI did not return a title. Please try again.")
    return {"title": title, "description": description, "tags": tags[:MAX_TAGS_CHARS]}
