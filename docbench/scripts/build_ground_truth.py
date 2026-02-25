#!/usr/bin/env python3
"""Merge individual annotation files into a single ground-truth JSON.

Outputs OmniDocBench-compatible format: a flat JSON array of page objects,
each with page_info (using page_attribute), layout_dets, and extra.relation.

Usage:
    python scripts/build_ground_truth.py
    python scripts/build_ground_truth.py --output data/ground_truth/docbench_gt.json
    python scripts/build_ground_truth.py --annotated-only
"""

import argparse
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANNOTATIONS_DIR = PROJECT_ROOT / "data" / "annotations"
GT_DIR = PROJECT_ROOT / "data" / "ground_truth"

# OmniDocBench language mapping
_LANG_MAP = {
    "en": "english", "english": "english",
    "zh": "simplified_chinese", "simplified_chinese": "simplified_chinese",
    "ko": "korean", "korean": "korean",
    "ja": "japanese", "japanese": "japanese",
    "ar": "arabic", "arabic": "arabic",
    "en_ch_mixed": "en_ch_mixed",
}

# OmniDocBench table language mapping
_TABLE_LANG_MAP = {
    "en": "table_en", "table_en": "table_en",
    "zh": "table_simplified_chinese", "table_simplified_chinese": "table_simplified_chinese",
    "ko": "table_korean", "table_korean": "table_korean",
    "ja": "table_japanese", "table_japanese": "table_japanese",
    "ar": "table_arabic", "table_arabic": "table_arabic",
    "table_en_ch_mixed": "table_en_ch_mixed",
}

# OmniDocBench text_language mapping
_TEXT_LANG_MAP = {
    "en": "text_english", "english": "text_english", "text_english": "text_english",
    "zh": "text_simplified_chinese", "simplified_chinese": "text_simplified_chinese",
    "ko": "text_korean", "korean": "text_korean", "text_korean": "text_korean",
    "ja": "text_japanese", "japanese": "text_japanese", "text_japanese": "text_japanese",
    "ar": "text_arabic", "arabic": "text_arabic", "text_arabic": "text_arabic",
}

# OmniDocBench data_source mapping
_DATA_SOURCE_MAP = {
    "pdf_native": "research_report",
    "pdf_scanned": "research_report",
    "ppt": "PPT2PDF",
    "": "",
}


def _clean_text(text: str) -> str:
    """Strip markdown formatting artifacts from PaddleOCR text."""
    if not text:
        return text
    # Remove markdown heading prefixes
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    # Remove bold/italic markers
    text = re.sub(r"\*{1,3}(.+?)\*{1,3}", r"\1", text)
    return text.strip()


def _html_to_plain_text(html: str) -> str:
    """Extract plain text from table HTML for the text field."""
    if not html:
        return ""
    # Remove tags, keep content
    text = re.sub(r"<[^>]+>", " ", html)
    # Collapse whitespace
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _normalize_table_html(html: str) -> str:
    """Normalize table HTML to OmniDocBench style (no inline styles, no border)."""
    if not html:
        return html
    # Remove border attributes
    html = re.sub(r'\s*border="[^"]*"', "", html)
    html = re.sub(r"\s*border=\d+", "", html)
    # Remove inline styles
    html = re.sub(r"\s*style='[^']*'", "", html)
    html = re.sub(r'\s*style="[^"]*"', "", html)
    # Clean up empty attributes from tag
    html = re.sub(r"<table\s*>", "<table>", html)
    return html


def _normalize_table_attribute(attr: dict, page_lang: str = "en") -> dict:
    """Ensure table attributes match OmniDocBench format."""
    lang = attr.get("language", "")
    # Use page language if table language is missing or is a default
    if not lang or lang == "table_en":
        lang = page_lang
    return {
        "table_layout": attr.get("table_layout", "horizontal"),
        "with_span": attr.get("with_span", False),
        "line": attr.get("line", "fewer_line"),
        "language": _TABLE_LANG_MAP.get(lang, "table_en"),
        "include_equation": attr.get("include_equation", False),
        "include_photo": attr.get("include_photo", False),
        "include_background": attr.get("include_background", False),
        "with_structured_text": attr.get("with_structured_text", False),
    }


def _normalize_page_attribute(attrs: dict) -> dict:
    """Convert page attributes to OmniDocBench page_attribute format."""
    lang = attrs.get("language", "")
    data_source = attrs.get("data_source", "")
    layout = attrs.get("layout", "")
    special = attrs.get("special_issues", attrs.get("special_issue", []))

    return {
        "data_source": _DATA_SOURCE_MAP.get(data_source, data_source) or "",
        "language": _LANG_MAP.get(lang, lang) or "",
        "layout": layout or "",
        "special_issue": special if special else [],
    }


def _transform_document(anno: dict) -> dict:
    """Transform internal annotation format to OmniDocBench-compatible output."""
    pi = anno.get("page_info", {})
    attrs = pi.get("attributes", pi.get("page_attribute", {}))

    # Determine page language for text attributes
    page_lang = attrs.get("language", "en")
    text_language = _TEXT_LANG_MAP.get(page_lang, "text_english")

    page_info = {
        "page_no": pi.get("page_no", 1),
        "height": pi.get("height", 0),
        "width": pi.get("width", 0),
        "image_path": pi.get("image_path", ""),
        "page_attribute": _normalize_page_attribute(attrs),
    }

    layout_dets = []
    for det in anno.get("layout_dets", []):
        out = {
            "category_type": det["category_type"],
            "poly": det["poly"],
            "ignore": det.get("ignore", False),
            "order": det.get("order", 0),
            "anno_id": det.get("anno_id", 0),
        }

        cat = det["category_type"]

        # Text content
        text = det.get("text", "")
        if cat == "table" and text.lstrip().startswith("<table"):
            # Table text field contains HTML — extract plain text instead
            out["text"] = _html_to_plain_text(text)
        else:
            out["text"] = _clean_text(text)

        # Table-specific fields
        if cat == "table":
            html = det.get("html", "")
            if html:
                out["html"] = _normalize_table_html(html)
            attr = det.get("attribute", {})
            out["attribute"] = _normalize_table_attribute(attr, page_lang)

        # Text block attributes
        elif cat in ("text_block", "title", "header", "footer",
                     "page_number", "page_footnote", "reference",
                     "list_item", "code_txt"):
            out["attribute"] = {
                "text_language": text_language,
                "text_background": "white",
                "text_rotate": "normal",
            }

        layout_dets.append(out)

    # Relations → extra.relation (OmniDocBench format)
    relations = anno.get("relations", [])
    extra_relations = []
    for rel in relations:
        extra_relations.append({
            "source_anno_id": rel["source_anno_id"],
            "target_anno_id": rel["target_anno_id"],
            "relation_type": rel.get("relation_type", "parent_son"),
        })

    return {
        "page_info": page_info,
        "layout_dets": layout_dets,
        "extra": {"relation": extra_relations},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build merged ground-truth JSON")
    parser.add_argument("--output", type=Path, default=GT_DIR / "docbench_gt.json",
                        help="Output path")
    parser.add_argument("--annotated-only", action="store_true",
                        help="Skip documents with empty layout_dets")
    parser.add_argument("--include", nargs="+", metavar="DOC_ID",
                        help="Only include specific doc IDs (e.g. fiscal_page_001)")
    args = parser.parse_args()

    if not ANNOTATIONS_DIR.exists():
        log.error("Annotations directory not found: %s", ANNOTATIONS_DIR)
        return

    anno_files = sorted(ANNOTATIONS_DIR.glob("*.json"))
    if not anno_files:
        log.warning("No annotation files found")
        return

    include_set = set(args.include) if args.include else None

    pages = []
    skipped = 0

    for path in anno_files:
        if include_set and path.stem not in include_set:
            skipped += 1
            continue

        try:
            with open(path) as f:
                anno = json.load(f)
        except json.JSONDecodeError as e:
            log.warning("Skipping %s: %s", path.name, e)
            skipped += 1
            continue

        if args.annotated_only and not anno.get("layout_dets"):
            skipped += 1
            continue

        pages.append(_transform_document(anno))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with open(args.output, "w") as f:
        json.dump(pages, f, indent=2, ensure_ascii=False)

    total_blocks = sum(len(p.get("layout_dets", [])) for p in pages)
    log.info("Ground truth: %s", args.output)
    log.info("  Pages: %d (skipped %d) | Total blocks: %d",
             len(pages), skipped, total_blocks)


if __name__ == "__main__":
    main()
