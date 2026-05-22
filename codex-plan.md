<proposed_plan>
# Reproducible Kindle Annotation Annotator

## Summary
Create one reproducible Python program that reads `annotations.json` and `book.extractedimages.html`, maps Kindle annotations into the extracted HTML, and writes `book.annotated.html` plus a diagnostic report. The program will not rely on raw Kindle offsets directly because experiments showed `0/200` direct HTML-source matches; it will use anchor-assisted context matching against normalized visible text.

## Implementation Changes
- Add `annotate_book.py` with CLI defaults:
  - `--annotations annotations.json`
  - `--input book.extractedimages.html`
  - `--output book.annotated.html`
  - `--report annotation_report.json`
- Build a normalized coordinate stream from HTML text nodes with BeautifulSoup:
  - exclude `.img-description` text from matching coordinates;
  - keep `.img-description` nodes in output unchanged;
  - normalize whitespace, smart quotes, dashes, ellipses, NBSP, and Unicode compatibility forms.
- Map highlights using a deterministic pipeline:
  - create reliable anchors from long `.context` prefix matches;
  - interpolate predicted HTML-text positions from nearby anchors;
  - resolve each highlight near its prediction using context + Kindle length;
  - use whole-token roman numeral matching for section headings like `I`, `II`, `III`, `IV`;
  - use fuzzy matching only for OCR/source mismatches like `K enek` vs `Křenek` or `simul taneously` vs `simultaneously`.
- Wrap mapped highlights in:
  ```html
  <span class="highlight highlight-yellow">...</span>
  ```
  using color classes for `yellow`, `orange`, `blue`, and `pink`.
- Attach each `kindle.note` to the containing highlight when possible, otherwise to the nearest mapped highlight and flag the fallback in the report.
- For notes, wrap the target as:
  ```html
  <details class="annotation-note">
    <summary>highlighted target</summary>
    <div class="annotation-note-body">escaped note text with line breaks preserved</div>
  </details>
  ```
- Do not render Markdown in this first version. Escape note text as plain text and preserve newlines with simple line breaks or CSS `white-space: pre-wrap`.

## Known Data Handling
- Emit `annotation_report.json` with counts and per-annotation status: mapped, fuzzy, approximate note attachment, missing source text, or weak match.
- Treat the two missing roman section marker highlights (`II` near the film section and `IV` near the jazz/music section) as source gaps in `book.extractedimages.html`; do not silently claim exact mapping.
- Flag the known weak source mismatch where Kindle context says `August 1933.91...` but HTML text says `August 1934...`.
- Handle text spans that cross DOM text nodes by splitting text nodes and wrapping the resulting contiguous DOM range safely.

## Test Plan
- Run `annotate_book.py` and verify it creates `book.annotated.html` and `annotation_report.json`.
- Assert expected mapping quality based on experiments:
  - about `3178 / 3180` highlights mapped;
  - two missing section markers reported as source gaps;
  - weak/fuzzy cases listed in the report.
- Spot-check known cases:
  - first highlight maps to “The general approach of all three volumes…”
  - Bismarck highlight maps despite smart/straight apostrophe differences;
  - `Ernst K enek` maps to `Ernst Křenek`;
  - notes expand via `<details><summary>`;
  - note bodies display as escaped plain text with original line breaks;
  - image descriptions and image paths remain preserved.
- Validate output HTML parses successfully with BeautifulSoup and contains the injected style block, highlight spans, and note details.

## Assumptions
- The source file `book.extractedimages.html` remains unchanged.
- The canonical deliverable is the reproducible program plus its generated `book.annotated.html`.
- Markdown rendering is intentionally deferred to a later commit.
- Approximate or fuzzy mappings are acceptable only when explicitly reported.
</proposed_plan>

## Conversation Summary

- The original goal was to correlate Kindle annotation offsets and lengths from `annotations.json` with text in `book.extractedimages.html`, then generate annotated HTML with highlight spans and note details wrappers.
- Initial repository inspection found a small project with `annotations.json`, `book.extractedimages.html`, `book.html`, `book.md`, `book.json`, `analyze_annotations.py`, and `extract_images.py`.
- `annotations.json` contains 3,312 annotations: 3,180 highlights, 130 notes, and 2 bookmarks. Highlight colors are yellow, orange, blue, and pink.
- Directly applying Kindle `start` and `end` offsets to the raw HTML source failed because the HTML includes tags, extracted image markup, image descriptions, and formatting whitespace.
- Experiments showed that `.img-description` text must be excluded from the coordinate stream while still preserving those nodes in the output HTML.
- The strongest mapping approach was anchor-assisted context matching:
  - normalize HTML visible text and annotation context;
  - build reliable anchors from long context prefix matches;
  - interpolate expected HTML positions from nearby anchors;
  - resolve highlights near those predicted positions with context plus Kindle length;
  - use roman numeral-specific handling for section markers;
  - use fuzzy matching only for real OCR/source mismatches.
- The strict experiment mapped 3,178 of 3,180 highlights. The two misses were real source gaps where Kindle highlighted roman section headings `II` and `IV` that are absent from `book.extractedimages.html`.
- One known weak mismatch was identified: Kindle context says `August 1933.91...`, while the extracted HTML says `August 1934...`.
- Notes mostly attach to highlights: 109 of 130 notes are contained in or at the edge of a highlight, while 21 need nearest-highlight fallback and should be reported.
- The user clarified that the deliverable must include a single reproducible program in addition to the generated HTML.
- The user also clarified that Markdown rendering for notes should be deferred to a later commit; this first version should use escaped plain text while preserving line breaks.
- A competitor plan in `gemini-plan.md` was reviewed. It had good high-level ideas, especially text-to-DOM mapping and caution around cross-node wrapping, but was less evidence-based for this repository. The final recommendation was to use this plan as the base and borrow Gemini's monotonicity validation idea.
