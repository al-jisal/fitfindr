"""
Tests for the three FitFindr tools in tools.py.

search_listings is pure (no network), so it is tested directly.

suggest_outfit and create_fit_card call the Groq API through tools._chat().
We monkeypatch _chat() with a fake so the tests are deterministic and run
offline — we assert on the prompt the tool builds and on how it handles its
failure mode, not on any real model output.

Run with:  pytest tests/test_tools.py
"""

import pytest

import tools
from utils.data_loader import get_example_wardrobe, get_empty_wardrobe


# ── fixtures ────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_item():
    """A representative listing dict used across the LLM-tool tests."""
    return {
        "id": "lst_test",
        "title": "Y2K Baby Tee — Butterfly Print",
        "description": "Cute early 2000s baby tee with a butterfly graphic.",
        "category": "tops",
        "style_tags": ["y2k", "vintage", "graphic tee"],
        "size": "S/M",
        "condition": "excellent",
        "price": 18.0,
        "colors": ["white", "pink", "purple"],
        "brand": None,
        "platform": "depop",
    }


@pytest.fixture
def fake_chat(monkeypatch):
    """
    Replace tools._chat with a spy that records its calls and returns a fixed
    string, so LLM-backed tools can be tested without hitting the Groq API.
    """
    calls = []

    def _fake(prompt, temperature=0.7):
        calls.append({"prompt": prompt, "temperature": temperature})
        return "FAKE_LLM_RESPONSE"

    monkeypatch.setattr(tools, "_chat", _fake)
    return calls


# ── Tool 1: search_listings ───────────────────────────────────────────────--

def test_search_returns_relevant_matches():
    """Happy path: a clear query returns matches, best first."""
    results = tools.search_listings("vintage graphic tee")

    assert isinstance(results, list)
    assert len(results) > 0
    # Top hit should be a graphic/vintage tee, not an unrelated category.
    top = results[0]
    assert top["category"] == "tops"
    assert any(
        kw in (top["title"] + " " + " ".join(top["style_tags"])).lower()
        for kw in ("graphic", "tee", "vintage", "y2k")
    )


def test_search_respects_max_price():
    """Every returned listing must be at or below the price ceiling."""
    results = tools.search_listings("jeans", max_price=30)
    assert results, "expected at least one match under $30"
    assert all(item["price"] <= 30 for item in results)


def test_search_size_filter_is_case_insensitive_and_token_based():
    """'M' should match composite sizes like 'S/M'."""
    results = tools.search_listings("tee", size="m")
    assert results, "expected size-M tops to match"
    for item in results:
        size = item["size"].lower()
        assert "m" in tools._tokenize(size) or "m" in size


def test_search_sorted_by_relevance():
    """Results must be in non-increasing relevance order (scores never rise)."""
    # Re-derive the scores the way search_listings does and confirm ordering.
    results = tools.search_listings("vintage denim jacket")
    assert len(results) >= 2
    keywords = [w for w in tools._tokenize("vintage denim jacket")
                if w not in tools._STOPWORDS]

    def score(item):
        strong = " ".join(
            [item["title"], " ".join(item["style_tags"]), item["category"]]
        ).lower()
        weak = " ".join(
            [item["description"], " ".join(item["colors"]), item["brand"] or ""]
        ).lower()
        s = 0
        for kw in keywords:
            if kw in strong:
                s += 2
            elif kw in weak:
                s += 1
        return s

    scores = [score(item) for item in results]
    assert scores == sorted(scores, reverse=True)


def test_search_no_match_returns_empty_list():
    """FAILURE MODE: nothing matches → empty list, no exception raised."""
    results = tools.search_listings("designer ballgown", max_price=5)
    assert results == []


# ── Tool 2: suggest_outfit ────────────────────────────────────────────────--

def test_suggest_outfit_with_wardrobe_uses_named_pieces(sample_item, fake_chat):
    """Happy path: the prompt should reference actual wardrobe item names."""
    wardrobe = get_example_wardrobe()
    result = tools.suggest_outfit(sample_item, wardrobe)

    assert result == "FAKE_LLM_RESPONSE"
    assert len(fake_chat) == 1
    prompt = fake_chat[0]["prompt"]
    # The new item and at least one owned piece should appear in the prompt.
    assert sample_item["title"] in prompt
    first_owned = wardrobe["items"][0]["name"]
    assert first_owned in prompt


def test_suggest_outfit_empty_wardrobe_falls_back_to_general_advice(
    sample_item, fake_chat
):
    """FAILURE MODE: empty wardrobe → still returns a non-empty suggestion.

    The tool should take the general-advice branch: it must NOT inject any
    wardrobe item lines, but should still call the LLM and return its text.
    """
    result = tools.suggest_outfit(sample_item, get_empty_wardrobe())

    assert isinstance(result, str)
    assert result != ""
    assert len(fake_chat) == 1
    prompt = fake_chat[0]["prompt"]
    assert sample_item["title"] in prompt
    # General-advice branch acknowledges there is no wardrobe to draw from.
    assert "haven't told you" in prompt.lower() or "wardrobe" in prompt.lower()


def test_suggest_outfit_handles_none_wardrobe(sample_item, fake_chat):
    """A None wardrobe must be treated as empty, not crash."""
    result = tools.suggest_outfit(sample_item, None)
    assert result == "FAKE_LLM_RESPONSE"
    assert len(fake_chat) == 1


# ── Tool 3: create_fit_card ───────────────────────────────────────────────--

def test_create_fit_card_happy_path(sample_item, fake_chat):
    """Prompt should carry item name, price, and platform; high temperature."""
    result = tools.create_fit_card("Pair it with baggy jeans and sneakers.",
                                   sample_item)

    assert result == "FAKE_LLM_RESPONSE"
    assert len(fake_chat) == 1
    call = fake_chat[0]
    assert sample_item["title"] in call["prompt"]
    assert "18.00" in call["prompt"]
    assert sample_item["platform"] in call["prompt"]
    # Higher temperature for caption variety (per the spec).
    assert call["temperature"] >= 0.9


def test_create_fit_card_empty_outfit_returns_error_without_calling_llm(
    sample_item, fake_chat
):
    """FAILURE MODE: empty outfit → descriptive error string, no LLM call."""
    result = tools.create_fit_card("", sample_item)

    assert isinstance(result, str)
    assert result != ""
    assert "outfit" in result.lower()
    assert fake_chat == []  # guard must short-circuit before _chat()


def test_create_fit_card_whitespace_outfit_returns_error(sample_item, fake_chat):
    """FAILURE MODE: whitespace-only outfit is treated as missing input."""
    result = tools.create_fit_card("   \n  ", sample_item)

    assert "outfit" in result.lower()
    assert fake_chat == []
