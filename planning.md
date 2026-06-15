# FitFindr — planning.md

> Complete this document before writing any implementation code.
> Your spec and agent diagram are what you'll use to direct AI tools (Claude, Copilot, etc.) to generate your implementation — the more specific they are, the more useful the generated code will be.
> Your planning.md will be reviewed as part of your submission.
> Update it before starting any stretch features.

---

## Tools

List every tool your agent will use. For each tool, fill in all four fields.
You must have at least 3 tools. The three required tools are listed — add any additional tools below them.

### Tool 1: search_listings

**What it does:**   
Searches the mock listings dataset for items matching the description, optional size, and optional price ceiling.

**Input parameters:**    
- `description` (str): Keywords describing what the user is looking for (e.g., "vintage graphic tee").
- `size` (str): Size string to filter by, or None to skip size filtering. Matching is case-insensitive (e.g., "M" matches "S/M").
- `max_price` (float): Maximum price (inclusive), or None to skip price filtering.

**What it returns:**     
A list of matching listing dicts, sorted by relevance (best match first). 

Each listing dict has the following fields:  
id, title, description, category, style_tags (list), size,
condition, price (float), colors (list), brand, platform

**What happens if it fails or returns nothing:**  
Returns an empty list if nothing matches — does NOT raise an exception.

---

### Tool 2: suggest_outfit

**What it does:**   
Given a thrifted item and the user's wardrobe, it suggests 1–2 complete outfits.

**Input parameters:**    
- `new_item` (dict): A listing dict (the item the user is considering buying).
- `wardrobe` (dict): A wardrobe dict with an 'items' key containing a list of wardrobe item dicts. May be empty — needs to be handled gracefully.

**What it returns:**     
A non-empty string with outfit suggestions.

**What happens if it fails or returns nothing:**  
If the wardrobe is empty, offer general styling advice for the item rather than raising an exception or returning an empty string.

---

### Tool 3: create_fit_card

**What it does:**   
Generates a short, shareable outfit caption for the thrifted find.

**Input parameters:**    

- `outfit` (str): The outfit suggestion string from suggest_outfit().
- `new_item`(dict): The listing dict for the thrifted item.

**What it returns:**     
A 2–4 sentence string usable as an Instagram/TikTok caption.     
The caption should: 
    - Feel casual and authentic (like a real OOTD post, not a product description)   
    - Mention the item name, price, and platform naturally (once each)     
    - Capture the outfit vibe in specific terms   
    - Sound different each time for different inputs (use higher LLM temperature)    


**What happens if it fails or returns nothing:**  
If outfit is empty or missing, return a descriptive error message string — do NOT raise an exception.

---

### Additional Tools (if any)

<!-- Copy the block above for any tools beyond the required three -->

---

## Planning Loop

**How does your agent decide which tool to call next?**

The tool order never changes for this task — every query follows the same three
stages — so the agent does **not** ask an LLM to plan. The sequence is hardcoded
("straight-line") in `run_agent()`, which makes it deterministic, fast, and easy
to test. The fixed sequence is:

1. **Parse** the query into `description`, `size`, and `max_price` using regex
   (`_parse_query()` in agent.py). No LLM call — parsing is deterministic.
2. **search_listings(description, size, max_price)** — find matching items.
3. **suggest_outfit(selected_item, wardrobe)** — style the top result.
4. **create_fit_card(outfit_suggestion, selected_item)** — caption it.

The agent does not "decide" between tools; it runs them in order, passing each
result to the next via the session dict. The only branching is **early exit on
failure**: an empty/blank query, zero search results, or an exception from the
LLM-backed tools each set `session["error"]` and return immediately, so a later
tool is never called with empty input. (An LLM planning loop was considered but
rejected — it adds latency, cost, and nondeterminism with no benefit when the
path is always the same three tools.)


---

## State Management

**How does information from one tool get passed to the next?**

All state for a single interaction lives in one **session dict**, created by
`_new_session(query, wardrobe)` at the start of `run_agent()`. It is the single
source of truth — each stage reads what it needs from the dict and writes its
result back, and the next stage reads that result. There are no globals and no
hidden state; everything that happened is visible in the returned dict.

Fields and who writes them:

| Field | Type | Written by | Purpose |
|-------|------|-----------|---------|
| `query` | str | `_new_session` | The original user query, kept verbatim. |
| `parsed` | dict | Step 2 (`_parse_query`) | `{description, size, max_price}` extracted from the query; fed to `search_listings`. |
| `search_results` | list[dict] | Step 3 (`search_listings`) | All matching listings, best first. |
| `selected_item` | dict \| None | Step 4 | `search_results[0]` — the listing the outfit and caption are built around. |
| `wardrobe` | dict | `_new_session` | The user's wardrobe, passed into `suggest_outfit`. |
| `outfit_suggestion` | str \| None | Step 5 (`suggest_outfit`) | Outfit text; also the input to `create_fit_card`. |
| `fit_card` | str \| None | Step 6 (`create_fit_card`) | The final shareable caption. |
| `error` | str \| None | any failing step | `None` on success; a user-facing message if the run exited early. |

**How it flows:** the dict threads through the stages —
`parsed` → `search_listings` → `search_results` → `selected_item` →
`suggest_outfit` → `outfit_suggestion` → `create_fit_card` → `fit_card`.
On any failure (blank query, no results, or an LLM/API exception) the agent sets
`error` and returns the dict immediately, leaving the downstream output fields as
`None`. Callers (e.g. app.py) check `session["error"]` first, then read the
output fields.

---

## Error Handling

For each tool, describe the specific failure mode you're handling and what the agent does in response.

| Tool | Failure mode | Agent response |
|------|-------------|----------------|
| search_listings | No results match the query | Returns an empty list (never raises). `run_agent` detects the empty list, sets `session["error"]` to "No listings matched that search. Try fewer keywords, a larger budget, or a different size.", and returns early — `suggest_outfit`/`create_fit_card` are never called. The UI shows the message in the listing panel and leaves the other two blank. |
| suggest_outfit | Wardrobe is empty | Does not raise or return "". Detects the empty `items` list and takes the general-advice branch — prompts the LLM for generic styling ideas for the item (kinds of pieces, colors, vibe) and returns that non-empty string, so the flow continues normally to `create_fit_card`. |
| create_fit_card | Outfit input is missing or incomplete | Guards against an empty/whitespace `outfit` before any LLM call and returns a descriptive error string ("Can't write a caption yet — no outfit suggestion was provided…") instead of raising. In practice `suggest_outfit` always returns text, so this is a defensive backstop. |
| suggest_outfit / create_fit_card | Groq API/network error | `run_agent` wraps both LLM calls in try/except; any exception sets `session["error"]` to "Something went wrong generating styling ideas: …" and returns. The UI surfaces it in the listing panel rather than crashing. |
| handle_query (UI) | Empty or blank query | Caught before `run_agent` runs; returns "Please enter what you're looking for." in the listing panel with the other two blank. |

---

## Architecture

<!-- Draw a diagram of your agent showing how the components connect:
     User input → Planning Loop → Tools (search_listings, suggest_outfit, create_fit_card)
                                                                          ↕
                                                                   State / Session
     Show what triggers each tool, how state flows between them, and where error paths branch off.
     ASCII art, a Mermaid diagram (https://mermaid.js.org/syntax/flowchart.html), or an embedded
     sketch are all fine. You'll share this diagram with an AI tool when asking it to implement
     the planning loop and each individual tool. -->

Straight-line flow: a fixed sequence of stages, each writing to the session dict,
with early exit to `Return session` on any failure.

```mermaid
flowchart TD
    A["User query"] --> Z{"query blank?"}
    Z -->|"yes"| E1["session.error = 'Please enter what you're looking for.'"]
    E1 --> R["Return session"]

    Z -->|"no"| B["Parse query (regex)<br/>session.parsed = {description, size, max_price}"]
    B --> C["search_listings(description, size, max_price)<br/>session.search_results = [...]"]
    C --> G{"any results?"}

    G -->|"no"| E2["session.error = 'No listings matched...'"]
    E2 --> R

    G -->|"yes"| H["session.selected_item = search_results[0]"]
    H --> J["suggest_outfit(selected_item, wardrobe)<br/>session.outfit_suggestion = '...'"]
    J --> N["create_fit_card(outfit_suggestion, selected_item)<br/>session.fit_card = '...'"]
    N --> R

    J -.->|"Groq API error"| E3["session.error = 'Something went wrong...'"]
    N -.->|"Groq API error"| E3
    E3 --> R
```

---

## AI Tool Plan

I'm using Claude Code for all my implementations

**Milestone 3 — Individual tool implementations:**     
Using the Tools section in planning.md, implement search_listings(), suggest_fit(), and create_fit_card() in tools.py

inside a test_tools.py in a tests folder, write tests for the three tools using pytest. At least, a test for each failure mode

**Milestone 4 — Planning loop and state management:**  
read the planning loop section in planning.md, how does that compare to a for loop approach instead 

implement in agent.py the straight-line way, updating the planning loop section to reflect that. Also, update the state management section based on how the planning loop is implemented

---

## A Complete Interaction (Step by Step)

Write out what a full user interaction looks like from start to finish — tool call by tool call. Use a specific example query.

**Example user query:** "I'm looking for a vintage graphic tee under $30. I mostly wear baggy jeans and chunky sneakers. What's out there and how would I style it?"

(Wardrobe selected in the UI: **Example wardrobe** — baggy dark jeans, chunky white sneakers, oversized grey crewneck, black denim jacket, etc.)

**Step 0 — Session created.**
`handle_query()` in app.py checks the query is non-blank, maps the radio choice to
`get_example_wardrobe()`, and calls `run_agent(query, wardrobe)`. `run_agent` calls
`_new_session()`, so `session` starts as:
`{query: "...", parsed: {}, search_results: [], selected_item: None, wardrobe: {...}, outfit_suggestion: None, fit_card: None, error: None}`.

**Step 1 — Parse the query (no tool, no LLM).**
`_parse_query()` runs regex over the text and writes `session["parsed"]`:
```
{"description": "I'm looking for a vintage graphic tee . I mostly wear baggy
                 jeans and chunky sneakers. What's out there and how would I
                 style it?",
 "size": None,
 "max_price": 30.0}
```
It found "under $30" → `max_price = 30.0`; no explicit "size X" phrase, so `size = None`.

**Step 2 — `search_listings("...", size=None, max_price=30.0)`.**
The tool drops listings over $30, then scores the rest by keyword overlap
("vintage", "graphic", "tee" all hit style tags = strong matches). It returns
**24 matches**, best first, stored in `session["search_results"]`. The top hit is:
> **lst_006 — "Graphic Tee — 2003 Tour Bootleg Style"**, $24.00, size L, condition good, depop, tags: graphic tee / vintage / grunge / streetwear / band tee.

`session["selected_item"] = search_results[0]` (lst_006).

**Step 3 — `suggest_outfit(selected_item, wardrobe)`.**
The wardrobe is non-empty, so the tool builds a prompt listing the tee plus the
owned pieces by name and asks the LLM for 1–2 outfits. It returns something like:
> "Pair the bootleg graphic tee with your baggy dark-wash jeans and chunky white
> sneakers for an easy streetwear look — the boxy tee balances the loose jeans.
> To layer, throw the black denim jacket over the top…"

Stored in `session["outfit_suggestion"]`.

**Step 4 — `create_fit_card(outfit_suggestion, selected_item)`.**
The outfit string is non-empty (guard passes), so the tool prompts the LLM at high
temperature for a casual caption naming the item, price ($24.00), and platform
(depop) once each. It returns e.g.:
> "Bootleg tour tee scored on Depop for $24 🖤 styled with my baggy jeans + chunky
> sneakers and the black denim jacket on top. Worn-in graphic, perfect boxy fit —
> exactly the early-2000s vibe I was after."

Stored in `session["fit_card"]`. `session["error"]` is still `None`, so `run_agent`
returns the completed session.

**Final output to user:**
`handle_query()` sees no error, formats the listing via `_format_listing()`, and
populates the three Gradio panels:
- **🛍️ Top listing found** — the formatted lst_006 block (title, $24.00 · depop, size L · good, category, style tags, description).
- **👗 Outfit idea** — the outfit suggestion from Step 3.
- **✨ Your fit card** — the caption from Step 4.

**Alternate ending (no results):** had the query been "designer ballgown under $5",
Step 2 would return `[]`; `run_agent` sets `session["error"]` and returns early
*without* calling `suggest_outfit` or `create_fit_card`. `handle_query` then shows
the error in the first panel and leaves the other two blank.
