# FitFindr 🛍️

An AI agent that helps you shop secondhand fashion. Describe what you want in plain
language and FitFindr searches a catalog of secondhand listings, styles the best
match against your existing wardrobe, and writes a shareable "fit card" caption for
the find.

Example: *"vintage graphic tee under $30, size M"* → a matching Depop listing → an
outfit built from your closet → an Instagram/TikTok-ready caption.

---

## Setup

```bash
pip install -r requirements.txt
```

Set your Groq API key in a `.env` file at the project root (free key at
[console.groq.com](https://console.groq.com)):

```
GROQ_API_KEY=your_key_here
```

## How to Run

```bash
python app.py          # launch the Gradio web UI (http://localhost:7860)
python agent.py        # run two example interactions in the terminal (happy path + no-results)
pytest tests/          # run the tool test suite (offline — LLM calls are mocked)
```

The LLM-backed tools use the Groq model `llama-3.3-70b-versatile`.

---

## The Three Tools

All three tools live in [`tools.py`](tools.py) as named functions. Each is standalone
and independently testable.

### 1. `search_listings(description, size=None, max_price=None) → list[dict]`

**Purpose:** Search the 40 mock listings for items matching the query.

**Inputs:**
- `description` (`str`) — keywords describing the item (e.g. `"vintage graphic tee"`).
- `size` (`str | None`) — size to filter by; case-insensitive and token-based, so `"M"` matches `"S/M"`. `None` skips the size filter.
- `max_price` (`float | None`) — inclusive price ceiling. `None` skips the price filter.

**Returns:** A `list[dict]` of matching listings, **sorted by relevance (best first)**.
Each dict has: `id`, `title`, `description`, `category`, `style_tags` (list), `size`,
`condition`, `price` (float), `colors` (list), `brand`, `platform`. Relevance is a
keyword-overlap score (matches in the title/style-tags/category count double; matches
in the description/colors/brand count single; zero-score listings are dropped).

**On failure / no match:** Returns an **empty list** — never raises.

### 2. `suggest_outfit(new_item, wardrobe) → str`

**Purpose:** Style the found item into 1–2 complete outfits.

**Inputs:**
- `new_item` (`dict`) — a listing dict (the item being considered).
- `wardrobe` (`dict`) — a wardrobe dict with an `items` list (may be empty).

**Returns:** A **non-empty `str`** with outfit suggestions. With a wardrobe, it names
specific owned pieces; with an empty wardrobe, it gives general styling advice.

**On failure / empty wardrobe:** Does not raise or return `""`. Falls back to the
general-advice branch so the workflow continues.

### 3. `create_fit_card(outfit, new_item) → str`

**Purpose:** Generate a short, shareable social caption for the find.

**Inputs:**
- `outfit` (`str`) — the outfit string returned by `suggest_outfit()`.
- `new_item` (`dict`) — the listing dict for the item.

**Returns:** A 2–4 sentence `str` caption that mentions the item name, price, and
platform once each, in a casual OOTD voice (generated at high temperature so repeated
calls vary).

**On failure / missing outfit:** If `outfit` is empty or whitespace, returns a
descriptive error string (no LLM call, no exception).

**All three tools in one interaction:** [`agent.py`](agent.py)'s `run_agent()` calls
`search_listings` → `suggest_outfit` → `create_fit_card` in sequence for every
successful query. Run `python agent.py` to see all three fire end to end.

---

## Multi-Step Workflow (End to End)

A single natural-language query flows all the way to a fit card through all three
tools. Walking through `"I'm looking for a vintage graphic tee under $30. I mostly
wear baggy jeans and chunky sneakers."` with the example wardrobe:

1. **Parse** — `_parse_query()` (regex, no LLM) extracts `description`, `size=None`, `max_price=30.0`.
2. **`search_listings("...", None, 30.0)`** — returns 24 matches under $30; the top hit is **lst_006 "Graphic Tee — 2003 Tour Bootleg Style"** ($24, Depop). The agent selects `search_results[0]`.
3. **`suggest_outfit(selected_item, wardrobe)`** — pairs the tee with the wardrobe's *baggy dark-wash jeans* and *chunky white sneakers*, layering the *black denim jacket*.
4. **`create_fit_card(outfit, selected_item)`** — writes a caption naming the tee, **$24**, and **Depop**.

The UI then shows the listing, the outfit, and the caption in three panels. A full
tool-call-by-tool-call narration (including the data passed at each step) is in the
**"A Complete Interaction"** section of [`planning.md`](planning.md).

---

## Planning Loop

The tool order is fixed for this task, so the agent uses a **deterministic
straight-line sequence** in `run_agent()` rather than an LLM planner. It is *not*
"call all three tools unconditionally" — the loop checks session state at each step
and branches accordingly:

| State checked | Trigger | Decision |
|---|---|---|
| Is the query blank? | empty / whitespace query | Set `error`, return — **no tools called**. |
| `search_results` after `search_listings` | list is empty (no match) | Set `error`, return — **`suggest_outfit` and `create_fit_card` are skipped**. |
| `search_results` non-empty | ≥1 match | Select `search_results[0]`, continue to styling. |
| LLM tool call | Groq raises (network/API) | Catch, set `error`, return — caption stage skipped. |

So a non-standard input takes a genuinely different path: a **no-results query calls
only `search_listings`**, while a happy-path query calls all three tools. This is
visible in `python agent.py`, which runs both a happy-path query and a deliberate
no-results query side by side.

**Specifically when `search_listings` returns no results:** `run_agent` detects the
empty list, sets
`session["error"] = "No listings matched that search. Try fewer keywords, a larger budget, or a different size."`,
and returns immediately. It never passes an empty result into `suggest_outfit`. The
UI surfaces that message in the listing panel and leaves the outfit and fit-card
panels blank.

---

## State Management

All state for one interaction lives in a single **session dict** created by
`_new_session(query, wardrobe)` in `run_agent()`. It is the single source of truth:
each step reads what it needs and writes its result back, and the next step reads that
result — **the user never re-enters anything between tools**.

| Field | Written when | Purpose |
|---|---|---|
| `query` | session start | original user text |
| `parsed` | after parsing | `{description, size, max_price}` for the search |
| `search_results` | after `search_listings` | all matches, best first |
| `selected_item` | after selection | `search_results[0]` |
| `outfit_suggestion` | after `suggest_outfit` | outfit text |
| `fit_card` | after `create_fit_card` | final caption |
| `error` | on any early exit | user-facing message; `None` on success |

**How state passes between tools (no re-entry):**
- The item returned by `search_listings` is stored as `selected_item` and passed
  **directly** into `suggest_outfit(selected_item, wardrobe)` — the user does not
  re-type the item.
- The string returned by `suggest_outfit` is stored as `outfit_suggestion` and passed
  **directly** into `create_fit_card(outfit_suggestion, selected_item)` — the outfit
  is never re-entered.

Callers (`app.py`) check `session["error"]` first, then read the output fields.

---

## Error Handling

Each tool has a defined failure mode and a specific, actionable agent response:

| Tool | Failure mode | Agent response |
|---|---|---|
| `search_listings` | No listing matches the query | Returns `[]`; `run_agent` stops and returns *"No listings matched that search. Try fewer keywords, a larger budget, or a different size."* — tells the user exactly what to adjust. |
| `suggest_outfit` | Wardrobe is empty | Falls back to general styling advice for the item instead of failing; workflow continues to the caption. |
| `create_fit_card` | `outfit` is missing/blank | Returns *"Can't write a caption yet — no outfit suggestion was provided. Run suggest_outfit() first…"* with no LLM call or exception. |
| `suggest_outfit` / `create_fit_card` | Groq API/network error | `run_agent` catches it and returns *"Something went wrong generating styling ideas: …"* instead of crashing the UI. |
| `handle_query` (UI) | Blank query | Returns *"Please enter what you're looking for."* before any agent work. |

**Concrete example from testing** — running the deliberate no-results query
`"designer ballgown size XXS under $5"` through the agent:

```
$ python agent.py
...
=== No-results path ===
Error message: No listings matched that search. Try fewer keywords, a larger budget, or a different size.
```

Here `search_listings` returned `[]` (a real failure, not an edge case), the agent
skipped the two LLM tools entirely, and the user got a specific next step. This same
query is wired into the UI's example list. Each tool's failure mode also has a
dedicated unit test in [`tests/test_tools.py`](tests/test_tools.py) (`pytest` → 11
passing).

---

## Reflection on the Spec

**Where the spec helped:** Writing each tool's inputs, return value, and failure mode
in [`planning.md`](planning.md) *before* coding meant each tool could be built and
unit-tested in isolation. For example, `search_listings`' scoring (filter by
price/size → score by keyword overlap → drop zeros → sort) came almost directly from
the Tool 1 spec, and the failure-mode rows mapped one-to-one onto the test cases.

**Where the implementation diverged from the spec, and why:** The original Planning
Loop spec described an **LLM-generated plan** (ask the model to produce an ordered
list of tool calls, then execute it). The implementation instead uses a
**deterministic straight-line sequence**. Because the tool order never varies for
this task, an LLM planner only adds latency, cost, and nondeterminism — and makes the
loop harder to test. The straight-line version produces identical behavior while being
deterministic and unit-testable, so `planning.md` was updated to document the
straight-line design and the reasoning.

---

## AI Usage Transparency

I used **Claude Code** as the primary implementation tool, directing it from the
specs in `planning.md`. Specific instances:

1. **Implementing the three tools.** I directed Claude Code to implement
   `search_listings`, `suggest_outfit`, and `create_fit_card` from the Tools section
   of `planning.md`. *What I reviewed/revised:* I had it run a live end-to-end call
   and confirmed the fit card mentioned the item, price, and platform exactly once
   each; I also chose/locked the Groq model (`llama-3.3-70b-versatile`) as a single
   module constant rather than hardcoding it per call.

2. **Choosing the planning-loop architecture.** I asked Claude Code to compare the
   spec's LLM-planning-loop against a plain straight-line approach, then implement the
   straight-line version. *What I overrode:* I rejected the original LLM-planner design
   from my own `planning.md` in favor of the deterministic sequence, and had the
   Planning Loop, State Management, and Architecture sections rewritten to match.

3. **Writing the tests.** I directed Claude Code to write `pytest` tests with at least
   one test per failure mode, mocking the Groq calls. *What I reviewed:* I confirmed
   the suite runs offline (LLM layer mocked) and that the `create_fit_card` test
   asserts the guard short-circuits *without* calling the model.

---

## Data

- `data/listings.json` — 40 mock secondhand listings across categories (tops, bottoms, outerwear, shoes, accessories) and styles (vintage, y2k, grunge, cottagecore, streetwear, …). Fields: `id`, `title`, `description`, `category`, `style_tags`, `size`, `condition`, `price`, `colors`, `brand`, `platform`.
- `data/wardrobe_schema.json` — the wardrobe format, an `example_wardrobe` (10 items), and an `empty_wardrobe` template.
- `utils/data_loader.py` — `load_listings()`, `get_example_wardrobe()`, `get_empty_wardrobe()`.

## Project Layout

```
fitfindr/
├── app.py                 # Gradio UI + handle_query()
├── agent.py               # run_agent() planning loop + query parsing
├── tools.py               # the three tools + Groq client
├── planning.md            # design spec (tools, planning loop, state, errors, walkthrough)
├── tests/test_tools.py    # pytest suite (one+ test per failure mode)
├── data/                  # listings.json, wardrobe_schema.json
└── utils/data_loader.py   # data loading helpers
```
