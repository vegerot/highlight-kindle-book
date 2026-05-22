#!/usr/bin/env python3

"""Annotate extracted book HTML with Kindle highlights and notes."""

from __future__ import annotations

import argparse
import bisect
import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup
from bs4.element import AttributeValueList, NavigableString

try:
    from rapidfuzz import fuzz
except ImportError:  # pragma: no cover - rapidfuzz is expected in the project venv.
    fuzz = None


COLOR_CLASSES = {"yellow", "orange", "blue", "pink"}
BLOCK_TAGS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "body",
    "dd",
    "details",
    "div",
    "dl",
    "dt",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "form",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
}

TRANSLATION_TABLE = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2026": "...",
        "\u00a0": " ",
        "\u2002": " ",
        "\u2003": " ",
        "\u2009": " ",
        "\ufeff": " ",
    }
)


@dataclass
class TextRef:
    node: NavigableString
    raw_offset: int


@dataclass
class MatchResult:
    annotation_index: int
    annotation: dict[str, Any]
    context: str
    status: str
    method: str
    html_start: int | None = None
    html_end: int | None = None
    target_len: int = 0
    predicted: int | None = None
    score: float | None = None
    reason: str | None = None
    matched_text: str = ""


@dataclass
class Segment:
    highlight_index: int
    start: int
    end: int
    text: str
    color: str
    is_first_segment: bool = False
    attached_notes: list[dict[str, Any]] = field(default_factory=list)
    orphan_notes: list[dict[str, Any]] = field(default_factory=list)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Annotate extracted book HTML with Kindle highlights and notes."
    )
    parser.add_argument("--annotations", default="annotations.json")
    parser.add_argument("--input", default="book.extractedimages.html")
    parser.add_argument("--output", default="book.annotated.html")
    parser.add_argument("--report", default="annotation_report.json")
    return parser.parse_args()


def normalize_text(text: str | None) -> str:
    normalized = unicodedata.normalize("NFKC", text or "").translate(TRANSLATION_TABLE)
    return re.sub(r"\s+", " ", normalized).strip()


def normalize_char(char: str) -> str:
    return unicodedata.normalize("NFKC", char).translate(TRANSLATION_TABLE)


def text_node_is_excluded(node: NavigableString) -> bool:
    parent = node.parent
    while parent is not None:
        name = getattr(parent, "name", None)
        if name in {"script", "style"}:
            return True
        classes = parent.get("class") if hasattr(parent, "get") else None
        if classes and "img-description" in classes:
            return True
        parent = parent.parent
    return False


def build_text_index(
    soup: BeautifulSoup,
) -> tuple[str, list[TextRef], dict[int, int], dict[int, NavigableString]]:
    chars: list[str] = []
    refs: list[TextRef] = []
    node_order: dict[int, int] = {}
    node_by_id: dict[int, NavigableString] = {}
    last_was_space = True

    for node in soup.descendants:
        if not isinstance(node, NavigableString) or text_node_is_excluded(node):
            continue
        node_id = id(node)
        if node_id not in node_order:
            node_order[node_id] = len(node_order)
            node_by_id[node_id] = node
        for raw_offset, char in enumerate(str(node)):
            for out_char in normalize_char(char):
                if out_char.isspace():
                    if not last_was_space:
                        chars.append(" ")
                        refs.append(TextRef(node, raw_offset))
                        last_was_space = True
                else:
                    chars.append(out_char)
                    refs.append(TextRef(node, raw_offset))
                    last_was_space = False

    start = 0
    end = len(chars)
    while start < end and chars[start] == " ":
        start += 1
    while end > start and chars[end - 1] == " ":
        end -= 1

    return "".join(chars[start:end]), refs[start:end], node_order, node_by_id


def unique_lengths(*lengths: int) -> list[int]:
    seen: set[int] = set()
    output: list[int] = []
    for length in lengths:
        if length > 0 and length not in seen:
            seen.add(length)
            output.append(length)
    return output


def find_all(stream: str, needle: str, start: int = 0, end: int | None = None, limit: int = 10000) -> list[int]:
    if not needle:
        return []
    if end is None:
        end = len(stream)
    positions: list[int] = []
    pos = max(0, start)
    while True:
        pos = stream.find(needle, pos, end)
        if pos < 0:
            break
        positions.append(pos)
        if len(positions) >= limit:
            break
        pos += 1
    return positions


def prefix_lengths(context_len: int, minimum: int = 15) -> list[int]:
    return unique_lengths(
        min(120, context_len),
        100,
        80,
        60,
        50,
        40,
        30,
        20,
        15,
        minimum,
    )


def roman_variants(context: str) -> list[str]:
    compact = context.replace(" ", "")
    if not compact or not re.fullmatch(r"[IVX]+", compact):
        return []
    variants = [context, compact, " ".join(compact)]
    return list(dict.fromkeys(variant for variant in variants if variant))


def is_whole_token(stream: str, pos: int, text: str) -> bool:
    before = stream[pos - 1 : pos]
    after = stream[pos + len(text) : pos + len(text) + 1]
    return (not before or not before.isalpha()) and (not after or not after.isalpha())


def target_length(annotation: dict[str, Any], context: str, matched_len: int | None = None) -> int:
    kindle_len = max(0, int(annotation["end"]) - int(annotation["start"]))
    if matched_len is not None and kindle_len <= 2:
        return matched_len
    if kindle_len <= 2 and context:
        return len(context)
    return max(kindle_len, 1)


def build_anchor_matches(
    highlights: list[tuple[int, dict[str, Any], str]], stream: str
) -> tuple[dict[int, MatchResult], list[tuple[int, int]]]:
    anchor_matches: dict[int, MatchResult] = {}
    anchors: list[tuple[int, int]] = []

    for annotation_index, annotation, context in highlights:
        if len(context) < 15:
            continue
        chosen: tuple[int, int, int] | None = None
        for length in prefix_lengths(len(context), minimum=15):
            if length > len(context) or length < 15:
                continue
            matches = find_all(stream, context[:length], limit=250)
            if not matches:
                continue
            best = min(matches, key=lambda pos: abs(pos - int(annotation["start"])))
            chosen = (best, length, len(matches))
            break
        if chosen is None:
            continue

        html_start, prefix_len, match_count = chosen
        delta = html_start - int(annotation["start"])
        if abs(delta) <= 10000:
            length = target_length(annotation, context)
            result = MatchResult(
                annotation_index=annotation_index,
                annotation=annotation,
                context=context,
                status="mapped",
                method=f"anchor_prefix_{prefix_len}",
                html_start=html_start,
                html_end=min(len(stream), html_start + length),
                target_len=length,
                score=1.0,
                reason=f"{match_count} global prefix matches; nearest to Kindle offset",
            )
            anchor_matches[annotation_index] = result
            anchors.append((int(annotation["start"]), html_start))

    anchors.sort()
    return anchor_matches, anchors


def predict_html_position(kindled_start: int, anchors: list[tuple[int, int]]) -> int:
    if not anchors:
        return kindled_start
    starts = [anchor[0] for anchor in anchors]
    index = bisect.bisect_left(starts, kindled_start)
    if index == 0:
        first_kindle, first_html = anchors[0]
        return kindled_start + (first_html - first_kindle)
    if index >= len(anchors):
        last_kindle, last_html = anchors[-1]
        return kindled_start + (last_html - last_kindle)

    left_kindle, left_html = anchors[index - 1]
    right_kindle, right_html = anchors[index]
    if right_kindle == left_kindle:
        return left_html
    ratio = (kindled_start - left_kindle) / (right_kindle - left_kindle)
    return round(left_html + ratio * (right_html - left_html))


def fuzzy_ratio(left: str, right: str) -> float:
    if fuzz is not None:
        return float(fuzz.ratio(left, right)) / 100.0
    return SequenceMatcher(None, left, right).ratio()


def fuzzy_find(stream: str, context: str, predicted: int, desired_len: int) -> tuple[int, str, float] | None:
    if len(context) < 8:
        return None

    window = 3000
    start = max(0, predicted - window)
    end = min(len(stream), predicted + window)
    probe_len = min(max(len(context), desired_len, 30), 220)
    compare_len = min(len(context), probe_len, 120)
    step = 1 if end - start <= 1500 else 2

    best: tuple[float, float, int] | None = None
    for pos in range(start, max(start, end - probe_len + 1), step):
        candidate = stream[pos : pos + probe_len]
        score = fuzzy_ratio(context[:compare_len], candidate[:compare_len])
        adjusted = score - (abs(pos - predicted) / 100000)
        if best is None or adjusted > best[0]:
            best = (adjusted, score, pos)

    if best is not None and best[1] >= 0.72:
        return best[2], "fuzzy", best[1]
    return None


def resolve_near_prediction(
    annotation_index: int,
    annotation: dict[str, Any],
    context: str,
    stream: str,
    predicted: int,
) -> MatchResult:
    variants = roman_variants(context)
    search_start = max(0, predicted - 3000)
    search_end = min(len(stream), predicted + 3000)

    if variants:
        candidates: list[tuple[int, str]] = []
        for variant in variants:
            for pos in find_all(stream, variant, search_start, search_end, limit=500):
                if is_whole_token(stream, pos, variant):
                    candidates.append((pos, variant))
        if candidates:
            html_start, variant = min(candidates, key=lambda item: abs(item[0] - predicted))
            length = target_length(annotation, context, matched_len=len(variant))
            return MatchResult(
                annotation_index=annotation_index,
                annotation=annotation,
                context=context,
                status="mapped",
                method=f"roman_exact_{variant}",
                html_start=html_start,
                html_end=min(len(stream), html_start + length),
                target_len=length,
                predicted=predicted,
                score=1.0,
            )
        return MatchResult(
            annotation_index=annotation_index,
            annotation=annotation,
            context=context,
            status="missing_source",
            method="roman_unmapped",
            predicted=predicted,
            reason="Roman section marker was not found near predicted HTML position",
        )

    if not context:
        return MatchResult(
            annotation_index=annotation_index,
            annotation=annotation,
            context=context,
            status="missing_source",
            method="no_context",
            predicted=predicted,
            reason="Highlight has no context text",
        )

    min_prefix = len(context) if len(context) < 10 else 10
    for length in prefix_lengths(len(context), minimum=min_prefix):
        if length > len(context) or length < min_prefix:
            continue
        matches = find_all(stream, context[:length], search_start, search_end, limit=500)
        if not matches:
            continue
        html_start = min(matches, key=lambda pos: abs(pos - predicted))
        desired_len = target_length(annotation, context)
        return MatchResult(
            annotation_index=annotation_index,
            annotation=annotation,
            context=context,
            status="mapped",
            method=f"window_prefix_{length}",
            html_start=html_start,
            html_end=min(len(stream), html_start + desired_len),
            target_len=desired_len,
            predicted=predicted,
            score=1.0,
        )

    desired_len = target_length(annotation, context)
    fuzzy = fuzzy_find(stream, context, predicted, desired_len)
    if fuzzy is not None:
        html_start, method, score = fuzzy
        return MatchResult(
            annotation_index=annotation_index,
            annotation=annotation,
            context=context,
            status="fuzzy",
            method=method,
            html_start=html_start,
            html_end=min(len(stream), html_start + desired_len),
            target_len=desired_len,
            predicted=predicted,
            score=score,
        )

    return MatchResult(
        annotation_index=annotation_index,
        annotation=annotation,
        context=context,
        status="missing_source",
        method="unmapped",
        predicted=predicted,
        reason="No exact or fuzzy match found near predicted HTML position",
    )


def classify_match_quality(result: MatchResult, stream: str) -> MatchResult:
    if result.html_start is None or result.html_end is None:
        return result

    result.matched_text = stream[result.html_start : result.html_end]
    context = result.context
    inspection_text = stream[
        result.html_start : min(len(stream), result.html_start + max(result.target_len, len(context), 30))
    ]

    if result.status == "fuzzy":
        return result
    if roman_variants(context):
        if any(inspection_text.startswith(variant) for variant in roman_variants(context)):
            result.status = "mapped"
        else:
            result.status = "weak_match"
            result.reason = "Roman match content did not match expected variant"
        return result
    if context and inspection_text.startswith(context):
        result.status = "mapped"
        return result
    if len(context) >= 15 and inspection_text.startswith(context[:15]):
        result.status = "mapped_prefix"
        result.reason = "Matched context prefix but not full context"
        return result

    compare_len = min(len(context), len(inspection_text), 120)
    if compare_len:
        ratio = fuzzy_ratio(context[:compare_len], inspection_text[:compare_len])
        if ratio >= 0.82:
            result.status = "fuzzy"
            result.score = max(result.score or 0.0, ratio)
            result.reason = "Matched text differs from Kindle context but is similar"
            return result

    result.status = "weak_match"
    result.reason = "Matched text differs substantially from Kindle context"
    return result


def map_highlights(
    annotations: list[dict[str, Any]], stream: str
) -> tuple[list[MatchResult], list[dict[str, Any]]]:
    highlights = [
        (index, annotation, normalize_text(annotation.get("context")))
        for index, annotation in enumerate(annotations)
        if annotation.get("type") == "kindle.highlight"
    ]
    anchor_matches, anchors = build_anchor_matches(highlights, stream)

    results: list[MatchResult] = []
    for annotation_index, annotation, context in highlights:
        if annotation_index in anchor_matches:
            result = anchor_matches[annotation_index]
            result.predicted = predict_html_position(int(annotation["start"]), anchors)
        else:
            predicted = predict_html_position(int(annotation["start"]), anchors)
            result = resolve_near_prediction(annotation_index, annotation, context, stream, predicted)
        results.append(classify_match_quality(result, stream))

    inversions: list[dict[str, Any]] = []
    previous: MatchResult | None = None
    for result in sorted(results, key=lambda item: (int(item.annotation["start"]), int(item.annotation["end"]))):
        if result.html_start is None:
            continue
        if previous is not None and previous.html_start is not None and result.html_start < previous.html_start:
            inversions.append(
                {
                    "annotation_index": result.annotation_index,
                    "kindle_start": result.annotation["start"],
                    "html_start": result.html_start,
                    "previous_annotation_index": previous.annotation_index,
                    "previous_kindle_start": previous.annotation["start"],
                    "previous_html_start": previous.html_start,
                    "context": result.annotation.get("context"),
                }
            )
        if previous is None or result.html_start >= (previous.html_start or -1):
            previous = result

    return results, inversions


def result_to_report(result: MatchResult) -> dict[str, Any]:
    annotation = result.annotation
    return {
        "annotation_index": result.annotation_index,
        "guid": annotation.get("guid"),
        "type": annotation.get("type"),
        "start": annotation.get("start"),
        "end": annotation.get("end"),
        "position": annotation.get("position"),
        "highlightColor": annotation.get("highlightColor"),
        "status": result.status,
        "method": result.method,
        "html_start": result.html_start,
        "html_end": result.html_end,
        "target_len": result.target_len,
        "predicted": result.predicted,
        "score": result.score,
        "reason": result.reason,
        "context": annotation.get("context"),
        "matched_text": result.matched_text,
    }


def nearest_mapped_highlight(
    note: dict[str, Any],
    mapped_results: list[MatchResult],
) -> tuple[MatchResult | None, int | None]:
    if not mapped_results:
        return None, None
    note_pos = int(note["start"])
    result = min(
        mapped_results,
        key=lambda item: min(
            abs(note_pos - int(item.annotation["start"])),
            abs(note_pos - int(item.annotation["end"])),
        ),
    )
    distance = min(
        abs(note_pos - int(result.annotation["start"])),
        abs(note_pos - int(result.annotation["end"])),
    )
    return result, distance


def attach_notes(
    annotations: list[dict[str, Any]],
    highlight_results: list[MatchResult],
) -> tuple[dict[int, list[dict[str, Any]]], dict[int, list[dict[str, Any]]], list[dict[str, Any]]]:
    mapped_by_index = {
        result.annotation_index: result
        for result in highlight_results
        if result.html_start is not None and result.status != "missing_source"
    }
    mapped_results = list(mapped_by_index.values())
    all_highlights = [
        result
        for result in highlight_results
        if result.annotation.get("type") == "kindle.highlight"
    ]

    attached: dict[int, list[dict[str, Any]]] = defaultdict(list)
    orphan_markers: dict[int, list[dict[str, Any]]] = defaultdict(list)
    note_reports: list[dict[str, Any]] = []

    for annotation_index, note in enumerate(annotations):
        if note.get("type") != "kindle.note":
            continue
        note_pos = int(note["start"])
        containing = [
            result
            for result in all_highlights
            if int(result.annotation["start"]) <= note_pos <= int(result.annotation["end"])
            and result.annotation_index in mapped_by_index
        ]
        if containing:
            target = min(
                containing,
                key=lambda result: int(result.annotation["end"]) - int(result.annotation["start"]),
            )
            attached[target.annotation_index].append(note)
            note_reports.append(
                {
                    "annotation_index": annotation_index,
                    "guid": note.get("guid"),
                    "start": note.get("start"),
                    "end": note.get("end"),
                    "status": "attached_to_containing_highlight",
                    "target_highlight_index": target.annotation_index,
                    "distance": 0,
                    "note": note.get("note"),
                }
            )
            continue

        target, distance = nearest_mapped_highlight(note, mapped_results)
        if target is not None:
            orphan_markers[target.annotation_index].append(note)
            note_reports.append(
                {
                    "annotation_index": annotation_index,
                    "guid": note.get("guid"),
                    "start": note.get("start"),
                    "end": note.get("end"),
                    "status": "orphan_attached_to_nearest_highlight",
                    "target_highlight_index": target.annotation_index,
                    "distance": distance,
                    "note": note.get("note"),
                }
            )
        else:
            note_reports.append(
                {
                    "annotation_index": annotation_index,
                    "guid": note.get("guid"),
                    "start": note.get("start"),
                    "end": note.get("end"),
                    "status": "orphan_unattached_no_mapped_highlights",
                    "target_highlight_index": None,
                    "distance": None,
                    "note": note.get("note"),
                }
            )

    return attached, orphan_markers, note_reports


def node_block_ancestor(node: NavigableString) -> int:
    parent = node.parent
    while parent is not None:
        if getattr(parent, "name", None) in BLOCK_TAGS:
            return id(parent)
        parent = parent.parent
    return id(node.parent) if node.parent is not None else id(node)


def build_segments(
    highlight_results: list[MatchResult],
    index_map: list[TextRef],
    node_order: dict[int, int],
    attached_notes: dict[int, list[dict[str, Any]]],
    orphan_markers: dict[int, list[dict[str, Any]]],
) -> dict[int, list[Segment]]:
    segments_by_node: dict[int, list[Segment]] = defaultdict(list)

    for result in highlight_results:
        if result.html_start is None or result.html_end is None or result.status == "missing_source":
            continue
        start = max(0, result.html_start)
        end = min(len(index_map), result.html_end)
        if start >= end:
            continue

        raw_by_node: dict[int, list[int]] = defaultdict(list)
        node_by_id: dict[int, NavigableString] = {}
        for index in range(start, end):
            ref = index_map[index]
            node_id = id(ref.node)
            raw_by_node[node_id].append(ref.raw_offset)
            node_by_id[node_id] = ref.node

        per_node_segments: list[tuple[int, int, int, NavigableString]] = []
        for node_id, offsets in raw_by_node.items():
            per_node_segments.append(
                (
                    node_order.get(node_id, 0),
                    min(offsets),
                    max(offsets) + 1,
                    node_by_id[node_id],
                )
            )
        per_node_segments.sort()

        first = True
        color = result.annotation.get("highlightColor") or "yellow"
        color = color if color in COLOR_CLASSES else "unknown"
        current_block: int | None = None
        for _, raw_start, raw_end, node in per_node_segments:
            block = node_block_ancestor(node)
            is_first_for_details = first or block != current_block
            segment = Segment(
                highlight_index=result.annotation_index,
                start=raw_start,
                end=raw_end,
                text=str(node)[raw_start:raw_end],
                color=color,
                is_first_segment=is_first_for_details,
            )
            if first:
                segment.attached_notes = attached_notes.get(result.annotation_index, [])
                segment.orphan_notes = orphan_markers.get(result.annotation_index, [])
            segments_by_node[id(node)].append(segment)
            first = False
            current_block = block

    for node_segments in segments_by_node.values():
        node_segments.sort(key=lambda item: (item.start, item.end))
    return segments_by_node


def combined_note_text(notes: list[dict[str, Any]]) -> str:
    return "\n\n---\n\n".join(note.get("note") or "" for note in notes)


def make_highlight_mark(soup: BeautifulSoup, color: str, text: str):
    mark = soup.new_tag("mark")
    mark["class"] = AttributeValueList(["highlight", f"highlight-{color}"])
    mark.string = text
    return mark


def make_note_details(
    soup: BeautifulSoup,
    summary_contents: list[Any],
    note_text: str,
    extra_class: str | None = None,
):
    details = soup.new_tag("details")
    classes = ["annotation-note"]
    if extra_class:
        classes.append(extra_class)
    details["class"] = AttributeValueList(classes)
    summary = soup.new_tag("summary")
    for content in summary_contents:
        summary.append(content)
    body = soup.new_tag("div")
    body["class"] = AttributeValueList(["annotation-note-body"])
    body.string = note_text
    details.append(summary)
    details.append(body)
    return details


def create_segment_nodes(soup: BeautifulSoup, segment: Segment) -> list[Any]:
    nodes: list[Any] = []
    if segment.orphan_notes:
        marker = soup.new_tag("span")
        marker["class"] = AttributeValueList(["orphan-note-label"])
        marker.string = "note"
        nodes.append(
            make_note_details(
                soup,
                [marker],
                combined_note_text(segment.orphan_notes),
                extra_class="orphan-note",
            )
        )

    span = make_highlight_mark(soup, segment.color, segment.text)
    if segment.attached_notes:
        nodes.append(
            make_note_details(
                soup,
                [span],
                combined_note_text(segment.attached_notes),
            )
        )
    else:
        nodes.append(span)
    return nodes


def apply_segments_to_dom(
    soup: BeautifulSoup,
    segments_by_node: dict[int, list[Segment]],
    node_by_id: dict[int, NavigableString],
    node_order: dict[int, int],
) -> None:
    for node_id in sorted(segments_by_node, key=lambda item: node_order.get(item, -1), reverse=True):
        node = node_by_id.get(node_id)
        if node is None or node.parent is None:
            continue
        text = str(node)
        segments = segments_by_node[node_id]

        new_nodes: list[Any] = []
        cursor = 0
        valid_segments: list[Segment] = []
        last_end = 0
        for segment in segments:
            start = max(0, min(len(text), segment.start))
            end = max(start, min(len(text), segment.end))
            if start < last_end:
                continue
            if start == end:
                continue
            segment.start = start
            segment.end = end
            segment.text = text[start:end]
            valid_segments.append(segment)
            last_end = end

        for segment in valid_segments:
            if cursor < segment.start:
                new_nodes.append(NavigableString(text[cursor : segment.start]))
            new_nodes.extend(create_segment_nodes(soup, segment))
            cursor = segment.end
        if cursor < len(text):
            new_nodes.append(NavigableString(text[cursor:]))

        if not new_nodes:
            continue
        for new_node in new_nodes:
            node.insert_before(new_node)
        node.extract()


def style_block() -> str:
    return """
body {
  font-family: Georgia, "Times New Roman", serif;
  line-height: 1.45;
  margin: 2rem auto;
  max-width: 880px;
  padding: 0 1rem;
}
.highlight {
  border-radius: 0.12em;
  box-decoration-break: clone;
  -webkit-box-decoration-break: clone;
  padding: 0.02em 0.08em;
}
.highlight-yellow { background: #fff59d; }
.highlight-orange { background: #ffd59e; }
.highlight-blue { background: #b8dcff; }
.highlight-pink { background: #ffc1d6; }
.highlight-unknown { background: #e6e6e6; }
details.annotation-note {
  display: inline;
}
details.annotation-note > summary {
  cursor: pointer;
  display: inline;
  list-style: none;
}
details.annotation-note > summary::-webkit-details-marker {
  display: none;
}
details.annotation-note > summary::after {
  color: #6b4e00;
  content: " [note]";
  font-family: system-ui, sans-serif;
  font-size: 0.75em;
  font-weight: 700;
}
details.annotation-note.orphan-note > summary::after {
  content: "";
}
.orphan-note-label {
  background: #fff3bf;
  border: 1px solid #e0b400;
  border-radius: 0.2em;
  color: #5c4700;
  cursor: pointer;
  font-family: system-ui, sans-serif;
  font-size: 0.72em;
  font-weight: 700;
  margin: 0 0.25em;
  padding: 0.02em 0.28em;
  text-transform: uppercase;
}
.annotation-note-body {
  background: #fffbea;
  border-left: 3px solid #d8a300;
  color: #242424;
  display: block;
  font-family: system-ui, sans-serif;
  font-size: 0.92rem;
  line-height: 1.4;
  margin: 0.35rem 0 0.65rem 1rem;
  padding: 0.55rem 0.75rem;
  white-space: pre-wrap;
}
img {
  max-width: 100%;
}
""".strip()


def build_output_document(soup: BeautifulSoup) -> str:
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            "<title>Annotated Kindle Highlights</title>",
            "<style>",
            style_block(),
            "</style>",
            "</head>",
            "<body>",
            str(soup),
            "</body>",
            "</html>",
            "",
        ]
    )


def build_report(
    annotations: list[dict[str, Any]],
    highlight_results: list[MatchResult],
    inversions: list[dict[str, Any]],
    note_reports: list[dict[str, Any]],
) -> dict[str, Any]:
    annotation_counts = Counter(annotation.get("type") for annotation in annotations)
    status_counts = Counter(result.status for result in highlight_results)
    method_counts = Counter(result.method.split("_", 1)[0] for result in highlight_results)
    skipped_bookmarks = [
        {
            "annotation_index": index,
            "guid": annotation.get("guid"),
            "start": annotation.get("start"),
            "end": annotation.get("end"),
        }
        for index, annotation in enumerate(annotations)
        if annotation.get("type") == "kindle.bookmark"
    ]
    note_status_counts = Counter(note["status"] for note in note_reports)

    return {
        "summary": {
            "total_annotations": len(annotations),
            "annotation_counts": dict(annotation_counts),
            "highlight_status_counts": dict(status_counts),
            "highlight_method_groups": dict(method_counts),
            "mapped_highlights": sum(
                1
                for result in highlight_results
                if result.html_start is not None and result.status != "missing_source"
            ),
            "total_highlights": len(highlight_results),
            "note_status_counts": dict(note_status_counts),
            "total_notes": len(note_reports),
            "skipped_bookmarks": len(skipped_bookmarks),
            "monotonicity_inversions": len(inversions),
            "rapidfuzz_available": fuzz is not None,
        },
        "highlights": [result_to_report(result) for result in highlight_results],
        "notes": note_reports,
        "bookmarks": skipped_bookmarks,
        "monotonicity_inversions": inversions,
    }


def main() -> None:
    args = parse_args()
    annotation_path = Path(args.annotations)
    input_path = Path(args.input)
    output_path = Path(args.output)
    report_path = Path(args.report)

    annotations_data = json.loads(annotation_path.read_text(encoding="utf-8"))
    annotations = annotations_data["annotations"]

    soup = BeautifulSoup(input_path.read_text(encoding="utf-8"), "html.parser")
    stream, index_map, node_order, node_by_id = build_text_index(soup)

    highlight_results, inversions = map_highlights(annotations, stream)
    attached_notes, orphan_markers, note_reports = attach_notes(annotations, highlight_results)
    segments_by_node = build_segments(
        highlight_results,
        index_map,
        node_order,
        attached_notes,
        orphan_markers,
    )
    apply_segments_to_dom(soup, segments_by_node, node_by_id, node_order)

    output_path.write_text(build_output_document(soup), encoding="utf-8")
    report = build_report(annotations, highlight_results, inversions, note_reports)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
