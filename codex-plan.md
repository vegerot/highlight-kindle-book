<proposed_plan>
# Reproducible Kindle Annotation Annotator

## Summary
Create one reproducible Python program that reads `annotations.json` and `book.extractedimages.html`, maps Kindle annotations into the extracted HTML, and writes `book.annotated.html` plus `annotation_report.json`. Raw Kindle offsets are not direct HTML indexes; experiments showed `0/200` direct matches. Use anchor-assisted context matching against normalized visible text, not cursor-only sequential search, because a bounded cursor experiment was poisoned by early wrong matches and mapped only `675 / 3180` highlights.

## Implementation Changes
- Add `annotate_book.py` with CLI defaults:
  - `--annotations annotations.json`
  - `--input book.extractedimages.html`
  - `--output book.annotated.html`
  - `--report annotation_report.json`
- Use `beautifulsoup4` for DOM parsing and install/use `rapidfuzz` for fuzzy fallback matching. Keep `lxml` optional; use it only if it preserves this fragment cleanly.
- Build a normalized coordinate stream and index map from HTML text nodes:
  - exclude `.img-description` text from matching coordinates;
  - keep `.img-description` nodes in output unchanged;
  - map each normalized character back to `(node_ref, raw_offset)`;
  - normalize whitespace, smart quotes, dashes, ellipses, NBSP, and Unicode compatibility forms.
- Map highlights with a deterministic pipeline:
  - create reliable anchors from long `.context` prefix matches;
  - interpolate predicted HTML-text positions from nearby anchors;
  - resolve each highlight near its prediction using context plus Kindle `end - start` length;
  - never use `len(context)` as the highlight endpoint because contexts are often truncated;
  - use whole-token roman numeral matching for section headings like `I`, `II`, `III`, `IV`;
  - use `rapidfuzz` only for OCR/source mismatches like `K enek` vs `Křenek`.
- Wrap mapped highlights in color spans. For spans crossing multiple DOM text nodes or block elements, split text nodes and mutate in reverse document order so offsets stay valid.
- Attach notes to containing highlights when possible; otherwise attach to the nearest mapped highlight with an orphan note marker and flag the fallback in the report.
- Render note bodies as escaped plain text with line breaks preserved via CSS `white-space: pre-wrap`; Markdown rendering is intentionally deferred.

## Output
- Generate a full HTML5 document around the annotated fragment with one injected `<style>` block.
- Use color classes for yellow, orange, blue, and pink highlights.
- Render notes with inline-safe `<details class="annotation-note">`, `<summary>`, and `.annotation-note-body`; set `details` and `summary` to `display: inline` so notes do not break paragraph flow.
- Avoid invalid cross-paragraph `<details>` nesting by wrapping valid segments separately or inserting an orphan marker near the target.

## Diagnostics And Known Data Handling
- Emit `annotation_report.json` with counts and per-annotation status: mapped, fuzzy, approximate note attachment, missing source text, weak match, skipped bookmark.
- Add monotonicity validation: mapped HTML positions should increase with Kindle positions; report inversions rather than silently accepting them.
- Treat the two missing roman section marker highlights (`II` near the film section and `IV` near the jazz/music section) as source gaps in `book.extractedimages.html`.
- Flag the known weak source mismatch where Kindle context says `August 1933.91...` but HTML text says `August 1934...`.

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
  - notes expand via inline `<details><summary>`;
  - note bodies display as escaped plain text with original line breaks;
  - image descriptions and image paths remain preserved.
- Validate output HTML parses successfully with BeautifulSoup and contains the injected style block, highlight spans, note details, and no highlight wrapper that illegally crosses block boundaries.

## Assumptions
- The source file `book.extractedimages.html` remains unchanged.
- The canonical deliverable is the reproducible program plus its generated `book.annotated.html`.
- Installing `rapidfuzz` in the venv is allowed.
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
- A competitor plan in `claude-plan.md` was reviewed. It had useful DOM implementation details, especially reverse-order mutation, full HTML output, orphan note markers, and inline note styling, but its `idx + len(context)` endpoint strategy is unsafe because many Kindle contexts are truncated.
- The user clarified that installing dependencies in the venv is allowed, so `rapidfuzz` is now part of the plan for fuzzy fallback matching.
- Feedback suggested simplifying anchor interpolation to cursor-only forward search. A bounded cursor experiment was run and mapped only `675 / 3180` highlights after early wrong matches poisoned later matching, so the plan keeps anchor-assisted interpolation.

## Full Conversation Summary

- The user started with a hard planning task: correlate Kindle annotation offsets and lengths from `annotations.json` with the text in `book.extractedimages.html`, then generate an annotated HTML file where highlights are wrapped in `<span class="highlight...">` and notes are represented with `<details><summary>`. The user explicitly asked not to implement yet.
- We inspected the repository and found the relevant files: `annotations.json`, `book.extractedimages.html`, `book.html`, `book.md`, `book.json`, `annotations_schema.json`, `analyze_annotations.py`, `extract_images.py`, `fetch-annotations.sh`, and `images/`.
- We inspected `annotations.json` and found 3,312 annotations: 3,180 `kindle.highlight`, 130 `kindle.note`, and 2 `kindle.bookmark` entries. Highlight colors are yellow, orange, blue, and pink.
- We inspected the existing helper scripts. `analyze_annotations.py` only counts highlight/note relationships, while `extract_images.py` uses BeautifulSoup to extract embedded image data and rewrite image sources.
- Early experiments showed Kindle `start` and `end` offsets do not directly index the raw HTML source, `book.html`, or `book.md`. A direct source-offset test produced `0 / 200` exact matches.
- We tested multiple derived text streams and found that a normalized visible-text stream from `book.extractedimages.html` works much better, especially when `.img-description` text is excluded from matching coordinates. The image-description text must remain in the output but should not participate in Kindle offset mapping.
- We tested context matching globally and near expected offsets. The best-performing strategy used normalized annotation context, normalized HTML text, and the Kindle `end - start` length to recover highlight spans.
- We ran deeper experiments and found a strict anchor-assisted approach mapped 3,178 of 3,180 highlights. The two misses were not ordinary algorithm failures: Kindle highlighted roman section headings `II` and `IV` that are absent from `book.extractedimages.html` at the expected positions.
- We identified important edge cases: `Ernst K enek` in Kindle context maps to `Ernst Křenek` in HTML, `simul taneously` maps to `simultaneously`, and one weak source mismatch says `August 1933.91...` in Kindle context while the HTML says `August 1934...`.
- We examined notes and found 109 of 130 notes fall inside or at the edge of a highlight. The remaining 21 notes need nearest-mapped-highlight fallback behavior and should be flagged in the diagnostic report.
- The first proposed plan specified `annotate_book.py`, `book.annotated.html`, and `annotation_report.json`, with anchor-assisted context matching, highlight color spans, note details wrappers, and a small Markdown renderer for note bodies.
- The user clarified that Markdown rendering should not be included in the first commit. The plan was updated to escape note text as plain text and preserve line breaks with CSS `white-space: pre-wrap`; Markdown rendering is deferred.
- The user provided `gemini-plan.md` from a competitor. We inspected it and concluded it had a good high-level text-to-DOM architecture and correctly warned about raw HTML regex, but it was theoretical, lacked repo-specific experimental results, did not mention `.img-description`, and leaned on broad sequential fuzzy matching. We decided to keep the Codex plan as the base and borrow Gemini's monotonicity validation and inline `<details>/<summary>` styling idea.
- The plan was written to `codex-plan.md` with the then-current plan and a conversation summary.
- The user provided `claude-plan.md` from another competitor. We inspected it and concluded it had stronger DOM implementation details than Gemini, including an index map, reverse document-order mutation, full HTML output, orphan note markers, and inline note display. However, it had a serious endpoint bug: it proposed `idx + len(normalized_context)`, which would under-highlight many annotations because Kindle contexts are often truncated. The correct endpoint must use Kindle `end - start` length, not `len(context)`.
- The user clarified that installing dependencies in the venv is allowed. The plan was updated to use `rapidfuzz` for fuzzy fallback matching while keeping anchor-assisted exact/context matching as the primary strategy. Optional `lxml` was allowed only if it preserves the fragment cleanly.
- The user shared feedback suggesting a hybrid approach and possibly simplifying anchor interpolation to cursor-only forward search. We tested a bounded cursor-only exact/prefix approach. It mapped only 675 of 3,180 highlights because early wrong matches poisoned the cursor and caused large downstream failure. That result strengthened the decision to keep anchor-assisted interpolation.
- The latest plan updates `codex-plan.md` to include: `rapidfuzz`, optional `lxml`, normalized character-to-DOM index mapping, anchor-assisted interpolation, Kindle-length endpoints, whole-token roman numeral handling, reverse-order DOM mutation, inline-safe details styling, orphan note markers, monotonicity validation, full HTML5 output, and diagnostic reporting.
- The current intended first implementation commit is scoped to the reproducible annotator program and generated HTML/report behavior. It intentionally excludes Markdown rendering for note bodies.
