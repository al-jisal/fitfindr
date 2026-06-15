"""
tools.py

The three required FitFindr tools. Each tool is a standalone function that
can be called and tested independently before being wired into the agent loop.

Complete and test each tool before moving to agent.py.

Tools:
    search_listings(description, size, max_price)  → list[dict]
    suggest_outfit(new_item, wardrobe)              → str
    create_fit_card(outfit, new_item)               → str
"""

import os
import re

from dotenv import load_dotenv
from groq import Groq

from utils.data_loader import load_listings

load_dotenv()

# Groq model used for the LLM-backed tools. Kept as a module constant so it
# can be swapped in one place if the hosted model name changes.
_MODEL = "llama-3.3-70b-versatile"


# ── Groq client ───────────────────────────────────────────────────────────────

def _get_groq_client():
    """Initialize and return a Groq client using GROQ_API_KEY from .env."""
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise ValueError(
            "GROQ_API_KEY not set. Add it to a .env file in the project root."
        )
    return Groq(api_key=api_key)


def _chat(prompt: str, temperature: float = 0.7) -> str:
    """Send a single user prompt to the Groq chat model and return its text."""
    client = _get_groq_client()
    response = client.chat.completions.create(
        model=_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
    )
    return response.choices[0].message.content.strip()


# ── search helpers ──────────────────────────────────────────────────────────--

# Common words that carry no matching signal, stripped before scoring.
_STOPWORDS = {
    "a", "an", "the", "for", "and", "or", "with", "in", "on", "of", "to",
    "i", "im", "am", "looking", "want", "need", "find", "some", "any",
    "size", "under", "below", "around", "about", "that", "this", "is",
    "my", "me", "something", "please", "thrifted", "secondhand",
}


def _tokenize(text: str) -> list[str]:
    """Lowercase a string and split it into alphanumeric word tokens."""
    return re.findall(r"[a-z0-9]+", text.lower())


def _size_matches(query_size: str, listing_size: str) -> bool:
    """
    Case-insensitive size match.

    A listing matches if the requested size appears as a whole token within the
    listing's size string, so "M" matches "S/M" (tokens: s, m) and "XL" matches
    "XL (oversized)". Falls back to a substring check for free-form sizes.
    """
    q = query_size.strip().lower()
    if not q:
        return True
    listing_tokens = _tokenize(listing_size)
    if q in listing_tokens:
        return True
    return q in listing_size.lower()


# ── Tool 1: search_listings ───────────────────────────────────────────────────

def search_listings(
    description: str,
    size: str | None = None,
    max_price: float | None = None,
) -> list[dict]:
    """
    Search the mock listings dataset for items matching the description,
    optional size, and optional price ceiling.

    Args:
        description: Keywords describing what the user is looking for
                     (e.g., "vintage graphic tee").
        size:        Size string to filter by, or None to skip size filtering.
                     Matching is case-insensitive (e.g., "M" matches "S/M").
        max_price:   Maximum price (inclusive), or None to skip price filtering.

    Returns:
        A list of matching listing dicts, sorted by relevance (best match first).
        Returns an empty list if nothing matches — does NOT raise an exception.

    Each listing dict has the following fields:
        id, title, description, category, style_tags (list), size,
        condition, price (float), colors (list), brand, platform

    TODO:
        1. Load all listings with load_listings().
        2. Filter by max_price and size (if provided).
        3. Score each remaining listing by keyword overlap with `description`.
        4. Drop any listings with a score of 0 (no relevant matches).
        5. Sort by score, highest first, and return the listing dicts.

    Before writing code, fill in the Tool 1 section of planning.md.
    """
    listings = load_listings()

    keywords = [w for w in _tokenize(description) if w not in _STOPWORDS]

    scored: list[tuple[int, dict]] = []
    for item in listings:
        # 1. Hard filters: price ceiling and size, if provided.
        if max_price is not None and item["price"] > max_price:
            continue
        if size is not None and not _size_matches(size, item["size"]):
            continue

        # 2. Score by keyword overlap. Matches in the title or style tags are
        #    stronger signals than matches buried in the long description.
        strong = " ".join(
            [item["title"], " ".join(item["style_tags"]), item["category"]]
        ).lower()
        weak = " ".join(
            [
                item["description"],
                " ".join(item["colors"]),
                item["brand"] or "",
            ]
        ).lower()

        score = 0
        for kw in keywords:
            if kw in strong:
                score += 2
            elif kw in weak:
                score += 1

        # If the user gave no usable keywords (e.g. just a size), keep every
        # item that passed the hard filters; otherwise require a real match.
        if not keywords:
            score = 1

        if score > 0:
            scored.append((score, item))

    # 3. Sort by score, highest first. Python's sort is stable, so listings
    #    with equal scores keep their original dataset order.
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [item for _, item in scored]


# ── Tool 2: suggest_outfit ────────────────────────────────────────────────────

def suggest_outfit(new_item: dict, wardrobe: dict) -> str:
    """
    Given a thrifted item and the user's wardrobe, suggest 1–2 complete outfits.

    Args:
        new_item: A listing dict (the item the user is considering buying).
        wardrobe: A wardrobe dict with an 'items' key containing a list of
                  wardrobe item dicts. May be empty — handle this gracefully.

    Returns:
        A non-empty string with outfit suggestions.
        If the wardrobe is empty, offer general styling advice for the item
        rather than raising an exception or returning an empty string.

    TODO:
        1. Check whether wardrobe['items'] is empty.
        2. If empty: call the LLM with a prompt for general styling ideas
           (what kinds of items pair well, what vibe it suits, etc.).
        3. If not empty: format the wardrobe items into a prompt and ask
           the LLM to suggest specific outfit combinations using the new item
           and named pieces from the wardrobe.
        4. Return the LLM's response as a string.

    Before writing code, fill in the Tool 2 section of planning.md.
    """
    item_summary = (
        f"- Title: {new_item['title']}\n"
        f"- Category: {new_item['category']}\n"
        f"- Colors: {', '.join(new_item['colors'])}\n"
        f"- Style tags: {', '.join(new_item['style_tags'])}\n"
        f"- Description: {new_item['description']}"
    )

    items = wardrobe.get("items", []) if wardrobe else []

    if not items:
        # No wardrobe to draw from — give general styling advice instead.
        prompt = (
            "You are a thoughtful secondhand-fashion stylist. A shopper is "
            "considering buying this thrifted item:\n\n"
            f"{item_summary}\n\n"
            "They haven't told you what's in their wardrobe. Suggest 1-2 "
            "complete outfit ideas built around this piece, naming the general "
            "kinds of items that pair well (e.g. 'baggy dark jeans', 'white "
            "sneakers'), the colors that work, and the overall vibe it suits. "
            "Keep it concrete and friendly, a few sentences total."
        )
    else:
        wardrobe_lines = "\n".join(
            f"- {it['name']} ({it['category']}; {', '.join(it['colors'])}; "
            f"{', '.join(it['style_tags'])})"
            for it in items
        )
        prompt = (
            "You are a thoughtful secondhand-fashion stylist. A shopper is "
            "considering buying this thrifted item:\n\n"
            f"{item_summary}\n\n"
            "Here is what they already own:\n"
            f"{wardrobe_lines}\n\n"
            "Suggest 1-2 complete outfits that combine the new item with "
            "specific pieces from their wardrobe, referring to those pieces by "
            "name. Explain briefly why each outfit works (color, silhouette, "
            "vibe). Keep it concrete and friendly, a few sentences per outfit."
        )

    return _chat(prompt, temperature=0.7)


# ── Tool 3: create_fit_card ───────────────────────────────────────────────────

def create_fit_card(outfit: str, new_item: dict) -> str:
    """
    Generate a short, shareable outfit caption for the thrifted find.

    Args:
        outfit:   The outfit suggestion string from suggest_outfit().
        new_item: The listing dict for the thrifted item.

    Returns:
        A 2–4 sentence string usable as an Instagram/TikTok caption.
        If outfit is empty or missing, return a descriptive error message
        string — do NOT raise an exception.

    The caption should:
    - Feel casual and authentic (like a real OOTD post, not a product description)
    - Mention the item name, price, and platform naturally (once each)
    - Capture the outfit vibe in specific terms
    - Sound different each time for different inputs (use higher LLM temperature)

    TODO:
        1. Guard against an empty or whitespace-only outfit string.
        2. Build a prompt that gives the LLM the item details and the outfit,
           and asks for a caption matching the style guidelines above.
        3. Call the LLM and return the response.

    Before writing code, fill in the Tool 3 section of planning.md.
    """
    # 1. Guard against an empty or whitespace-only outfit string.
    if not outfit or not outfit.strip():
        return (
            "Can't write a caption yet — no outfit suggestion was provided. "
            "Run suggest_outfit() first and pass its result in."
        )

    price = new_item.get("price")
    price_str = f"${price:.2f}" if isinstance(price, (int, float)) else "a steal"

    prompt = (
        "Write a short, shareable Instagram/TikTok caption for a thrifted "
        "outfit-of-the-day post. Make it sound like a real person hyped about "
        "their find — casual and authentic, NOT a product description.\n\n"
        f"The thrifted piece: {new_item['title']}\n"
        f"Price: {price_str}\n"
        f"Bought on: {new_item['platform']}\n"
        f"How it's styled: {outfit}\n\n"
        "Requirements:\n"
        "- 2 to 4 sentences.\n"
        f"- Mention the item name, the price ({price_str}), and the platform "
        f"({new_item['platform']}) naturally, once each.\n"
        "- Capture the specific vibe of the outfit, not generic hype.\n"
        "- Return ONLY the caption text, no preamble or quotation marks."
    )

    # Higher temperature so repeated calls / different inputs read differently.
    return _chat(prompt, temperature=0.95)
