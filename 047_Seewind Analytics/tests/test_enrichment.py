"""Tests for the AI enrichment step. No network: the LLM is replaced by fakes.

Run: uv run pytest -q
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from enrichment.__main__ import run as run_enrichment
from enrichment.classifier import CATEGORIES, classify, classify_rules, mask, validate
from generator.__main__ import run as run_generator
from generator.common import Settings
from ingestion.__main__ import load


def test_supporter_ids_are_masked_before_classification() -> None:
    assert mask("Spende SW-000768") == "Spende SW-ID"
    assert mask("SW-003757 Spende Weihnachten") == "SW-ID Spende Weihnachten"
    texts = [r["remittance_text"] for r in classify(["Spende SW-000768", "Spende SW-005900"])]
    assert texts == ["Spende SW-ID"]  # one distinct text, no ids


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("Spende", "general_donation"),
        ("Für eure Arbeit, danke!", "general_donation"),
        ("Spende Meeresschutz", "earmarked_topic"),
        ("SW-ID Spende Weihnachten", "christmas"),
        ("Spende - bitte keine Quittung", "receipt_waived"),
        ("Spendennr. SW-ID", "reference_only"),
        ("Mitgliedsbeitrag 2026", "other"),
    ],
)
def test_rules(text: str, category: str) -> None:
    assert classify_rules(text) == category


def test_llm_answers_outside_the_allowed_categories_are_rejected() -> None:
    texts = ["Spende", "Spende Weihnachten", "Zuwendung"]
    answer = [
        {"text": "Spende", "category": "general_donation"},  # valid
        {"text": "Spende Weihnachten", "category": "holiday_gift"},  # invented category
        {"text": "not asked about", "category": "other"},  # text we never sent
        "garbage",
    ]
    assert validate(texts, answer) == {"Spende": "general_donation"}
    assert validate(texts, {"not": "a list"}) == {}


def test_classify_uses_llm_where_valid_and_rules_elsewhere() -> None:
    def fake_llm(batch: list[str]) -> object:
        return [{"text": t, "category": "made_up" if "Weihnacht" in t else "other"} for t in batch]

    rows = {r["remittance_text"]: r for r in classify(["Spende", "Spende Weihnachten"], fake_llm)}
    assert rows["Spende"] == {"remittance_text": "Spende", "category": "other", "method": "llm"}
    assert rows["Spende Weihnachten"]["method"] == "rules"
    assert rows["Spende Weihnachten"]["category"] == "christmas"
    assert all(r["category"] in CATEGORIES for r in rows.values())


def test_a_failing_llm_never_blocks_the_load() -> None:
    def broken_llm(batch: list[str]) -> object:
        raise TimeoutError("API unreachable")

    rows = classify(["Spende", "Spende Meeresschutz"], broken_llm)
    assert {r["method"] for r in rows} == {"rules"}


def test_enrichment_writes_allowed_categories_once(tmp_path: Path) -> None:
    sources = tmp_path / "sources"
    run_generator(Settings(scale=0.05, out_dir=sources))
    db, pipelines = tmp_path / "w.duckdb", tmp_path / ".dlt"
    load(sources, db, pipelines)

    first = run_enrichment(db, pipelines)
    second = run_enrichment(db, pipelines)

    with duckdb.connect(str(db), read_only=True) as con:
        categories = {
            r[0]
            for r in con.execute(
                "SELECT DISTINCT category FROM raw.remittance_categories"
            ).fetchall()
        }
        leaked = con.execute(
            "SELECT count(*) FROM raw.remittance_categories "
            "WHERE regexp_matches(remittance_text, 'SW-[0-9]{6}')"
        ).fetchone()[0]
    assert first > 0 and second == 0  # repeat runs classify nothing new
    assert categories <= set(CATEGORIES)
    assert leaked == 0
