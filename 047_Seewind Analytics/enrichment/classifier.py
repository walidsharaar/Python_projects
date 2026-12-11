"""Classify the free-text purpose of bank transfers (camt.053 <Ustrd>) into fixed categories.

Two classifiers with the same contract: an LLM (Anthropic Messages API, used when
ANTHROPIC_API_KEY is set) and deterministic rules (always available, used in CI and as the
fallback). Whatever the LLM answers, only the allowed categories can come out: anything
else falls back to the rules for that text.

Privacy: supporter ids (SW-123456) are masked before any text leaves the machine, and only
distinct masked texts are sent, never names, IBANs or amounts.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Callable, Iterable

CATEGORIES = {
    "general_donation": "a plain donation without a stated purpose",
    "earmarked_topic": "a donation for a named topic or campaign (e.g. ocean, forest, climate)",
    "christmas": "a seasonal Christmas donation",
    "receipt_waived": "the donor asks for no donation receipt",
    "reference_only": "only a reference number, no words about the purpose",
    "other": "anything that fits none of the above",
}
SUPPORTER_ID = re.compile(r"SW-[0-9]{6}")
DEFAULT_MODEL = "claude-haiku-5-5"
API_URL = "https://api.anthropic.com/v1/messages"
log = logging.getLogger("enrichment")


def mask(text: str) -> str:
    """Replace supporter ids; dbt applies the same rule, so the masked text is the join key."""
    return SUPPORTER_ID.sub("SW-ID", text or "")


def classify_rules(text: str) -> str:
    t = text.lower()
    if "quittung" in t:
        return "receipt_waived"
    if "weihnacht" in t:
        return "christmas"
    if any(word in t for word in ("meer", "klima", "wald", "moor", "watt", "plastik")):
        return "earmarked_topic"
    if any(word in t for word in ("spende", "zuwendung", "danke", "arbeit")):
        words = re.sub(r"sw-id|spendennr\.?|[^a-zäöüß]", " ", t).split()
        return "general_donation" if words else "reference_only"
    if not re.sub(r"sw-id|[^a-zäöüß]", "", t):
        return "reference_only"
    return "other"


def validate(texts: list[str], answer: object) -> dict[str, str]:
    """Keep only well-formed LLM answers for texts we asked about and allowed categories."""
    result: dict[str, str] = {}
    if not isinstance(answer, list):
        return result
    asked = set(texts)
    for item in answer:
        if not isinstance(item, dict):
            continue
        text, category = item.get("text"), item.get("category")
        if text in asked and category in CATEGORIES:
            result[text] = category
    return result


def _prompt(texts: list[str]) -> str:
    categories = "\n".join(f"- {name}: {meaning}" for name, meaning in CATEGORIES.items())
    return (
        "You classify the purpose line of bank transfers to a German environmental NGO.\n"
        f"Categories:\n{categories}\n\n"
        "Answer with only a JSON array, one object per input line, in the same order: "
        '[{"text": <the input line exactly>, "category": <one category name>}].\n\n'
        "Input lines:\n" + json.dumps(texts, ensure_ascii=False)
    )


def call_anthropic(texts: list[str], model: str, api_key: str) -> object:
    """One Messages API call; returns the parsed JSON answer (or None if unusable)."""
    from dlt.sources.helpers.requests import Client

    session = Client(request_max_attempts=4).session
    response = session.post(
        API_URL,
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 4000,
            "messages": [{"role": "user", "content": _prompt(texts)}],
        },
        timeout=60,
    )
    response.raise_for_status()
    content = "".join(
        block.get("text", "")
        for block in response.json().get("content", [])
        if block.get("type") == "text"
    )
    match = re.search(r"\[.*\]", content, re.S)
    try:
        return json.loads(match.group(0)) if match else None
    except json.JSONDecodeError:
        return None


def classify(
    texts: Iterable[str],
    llm: Callable[[list[str]], object] | None = None,
    batch_size: int = 50,
) -> list[dict]:
    """Classify distinct masked texts. With llm=None (no API key) only the rules run."""
    distinct = sorted({mask(t) for t in texts if t})
    rows = []
    for start in range(0, len(distinct), batch_size):
        batch = distinct[start : start + batch_size]
        answers: dict[str, str] = {}
        if llm:
            try:
                answers = validate(batch, llm(batch))
            except Exception as err:  # API down, rate limit, bad JSON: never block the load
                log.warning("LLM call failed (%s); using rules for %d texts", err, len(batch))
        for text in batch:
            if text in answers:
                rows.append({"remittance_text": text, "category": answers[text], "method": "llm"})
            else:
                rows.append(
                    {"remittance_text": text, "category": classify_rules(text), "method": "rules"}
                )
    return rows


def llm_from_env() -> tuple[Callable[[list[str]], object] | None, str | None]:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None, None
    model = os.environ.get("SEEWIND_LLM_MODEL", DEFAULT_MODEL)
    return (lambda batch: call_anthropic(batch, model, api_key)), model
