# Plan: Inject Kindle annotations into `book.extractedimages.html`

## Context 🎯

`annotations.json` holds 3,312 Kindle annotations (3,180 highlights, 130 notes, 2 bookmarks) exported from Whispersync. We want to render them visually on top of `book.extractedimages.html` (a clean fragment extracted from the Kindle book) so the highlights are colored and the notes pop open inline.

**The hard part:** every annotation has a `start`/`end`/`position` in `positionType: "Mobi7"` — these are offsets into Amazon's *binary* Mobi format, not character offsets into our HTML. Empirically (`python -c '... ctx in clean_text ...'`):

- Mobi7 positions are monotonic across the file (sorted in book order) ✅
- But they do NOT map to any byte/char offset in `book.html`, `book.md`, or `book.extractedimages.html`.
- The `context` string on each highlight contains the **exact highlighted text** (~96% of highlights), so we use that as the match key — Mobi7 positions are demoted to a sort key for sequential disambiguation.
- For notes, `context` is usually `null`, but 109/130 notes have a `position` that falls inside some highlight's `[start, end]` range — so we attach those to their enclosing highlight. The remaining 21 are orphans.

## Approach

A single Python script `annotate.py` that consumes `annotations.json` + `book.extractedimages.html` and emits `book.annotated.html` (a full HTML5 document).

### 1. Load & classify annotations
- Read `annotations.json`, sort by `position`.
- Partition into `highlights`, `notes`, `bookmarks` (bookmarks dropped in v1 — flag in report).
- For each note, find the highlight whose `[start, end]` range contains `note.position`. If found, attach the note to that highlight (`highlight.attached_note = note`). The remaining ~21 stay as `orphan_notes`.

### 2. Build a text-position index over the HTML
- Parse `book.extractedimages.html` with **BeautifulSoup** (`bs4`, already in `.venv`).
- Walk the DOM in document order, collecting every `NavigableString` text node EXCEPT those inside `<div class="img-description">` (those would pollute the search space).
- Build two parallel structures:
  - `flat_norm`: a single normalized string — Unicode-normalized (NFKC), smart-quotes → ASCII, runs of whitespace → single space, lowercased.
  - `index_map`: list of `(node_ref, raw_offset_in_node)` tuples, one entry per character in `flat_norm`. This lets us translate any `flat_norm` slice back to one or more DOM text-node ranges.

### 3. Locate each highlight in the flat text
- Normalize each highlight's `context` with the **same** rules as `flat_norm`.
- Maintain a `cursor` (init `0`). For each highlight in Mobi7 order:
  - `idx = flat_norm.find(normalized_context, cursor)`.
  - If found: record `(idx, idx + len(normalized_context))`; advance `cursor = idx + len`. The monotonic Mobi7 order guarantees this forward-only search finds the right occurrence even when the same context appears twice.
  - If not found exactly: retry with a fuzzy search inside a small window starting at `cursor` (e.g., `rapidfuzz.fuzz.partial_ratio` over a 50k-char window). Empirically the misses come from HTML text-node breaks around italicized book titles, so whitespace normalization alone covers most of them; fuzzy is the safety net.
  - If still no match: record as `unmapped` in the diagnostic report and skip.

### 4. Translate flat-text spans back to DOM ranges
For each mapped highlight's `(flat_start, flat_end)`:
- Look up `index_map[flat_start]` and `index_map[flat_end - 1]` → first and last `(node, offset)`.
- Walk text nodes between them (in document order) to collect the full list of affected `NavigableString`s.
- Split the first and last nodes at the boundary offsets (BeautifulSoup: replace the `NavigableString` with two new strings).
- Wrap the middle text nodes (and the split-off ends) by replacing each with a new `<span class="highlight highlight-{color}">text</span>`. Mutate in **reverse document order** so earlier-node offsets remain valid. A highlight that spans across block elements (e.g., across two `<p>` tags) becomes multiple `<span>`s — one per block — which is the correct rendering anyway.

### 5. Wrap notes with `<details><summary>`
- **Attached notes** (highlight has a `attached_note`): when wrapping that highlight's span(s), make the outermost segment a `<details class="kindle-note">` whose `<summary>` contains the (already-color-wrapped) highlight text, followed by a sibling `<div class="note-body">` containing the note text (HTML-escaped, newlines preserved). Use `display: inline` on `<details>`/`<summary>` so it doesn't break paragraph flow.
- **Orphan notes**: for each, find the nearest neighbor highlight by Mobi7 position. Insert a `<details class="kindle-note orphan-note">` at the start of that neighbor's first text node. `<summary>` shows a small marker like "📝 note"; the body holds the escaped note text. The distinct `orphan-note` class lets you style them differently.

### 6. Build the output document
Construct the final HTML5 document by:
- Prepending `<!doctype html><html><head><meta charset="utf-8"><title>...</title><style>...</style></head><body>` and appending `</body></html>` around the (now-mutated) fragment.
- Inline `<style>` with:
  - `.highlight-yellow { background: #fff59d; }` (and `-orange`, `-pink`, `-blue` with appropriate colors)
  - `details.kindle-note { display: inline; }`
  - `details.kindle-note > summary { display: inline; cursor: pointer; }`
  - `details.kindle-note .note-body { display: block; margin: 0.25em 1em; padding: 0.5em; background: #fffbea; border-left: 3px solid #f0c040; white-space: pre-wrap; font-family: system-ui, sans-serif; }`
  - `.orphan-note > summary::before { content: "📝 "; }`

### 7. Diagnostic report
Print a summary to stdout: total annotations, mapped vs. unmapped highlights, attached vs. orphan notes, skipped bookmarks. Optionally write `annotation_report.json` listing each unmapped annotation with its context for debugging.

## Critical files

- **Input (read-only):** `annotations.json`, `book.extractedimages.html`
- **New file to create:** `annotate.py` (the script, ~250 lines)
- **Generated output:** `book.annotated.html`
- **Existing utilities to mirror style from:** `extract_images.py` (BeautifulSoup usage), `analyze_annotations.py` (annotation classification)

## Dependencies

- `beautifulsoup4` — already installed in `.venv`
- `rapidfuzz` — likely needs adding to `.venv`. Pure-Python `difflib.SequenceMatcher` could substitute if you want zero new deps.

## Verification

1. Activate venv and run: `source .venv/bin/activate && python annotate.py`
2. Confirm `book.annotated.html` is created and parses cleanly: `python -c "from bs4 import BeautifulSoup; BeautifulSoup(open('book.annotated.html'), 'html.parser')"`
3. Check that diagnostic counters look healthy: aim for ≥99% highlight mapping rate (3,150+ of 3,180).
4. Open `book.annotated.html` in a browser. Spot-check:
   - The first highlight ("The general approach of all three volumes…") is yellow.
   - A blue highlight is blue, a pink one pink, an orange one orange.
   - Clicking a `<details>` marker expands the note text inline without breaking paragraph flow.
   - The first orphan note (Kindle pos 555,817 — "The center party had been officially dissolved in 1933.") shows up at its nearest neighbor with the 📝 marker.
   - Images and `<div class="img-description">` blocks remain unchanged.
5. Sanity-check that no highlight `<span>` accidentally crosses an `</p>` (`grep -c '<span class="highlight' book.annotated.html` should yield ≥3,180 — multi-paragraph highlights split into multiple spans).
