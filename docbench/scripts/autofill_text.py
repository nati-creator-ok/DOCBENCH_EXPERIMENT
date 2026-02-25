#!/usr/bin/env python3
"""Auto-fill text content in annotations by extracting from source PDFs.

Usage:
    python scripts/autofill_text.py
    python scripts/autofill_text.py --pdf-dir data/pdfs
    python scripts/autofill_text.py --doc fiscal_page_001

Uses bounding boxes from annotations + the original PDF to extract the
actual text content via PyMuPDF, filling the "text" field automatically.
"""

import argparse
import json
import logging
import re
import sys
from pathlib import Path

import fitz  

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANNOTATIONS_DIR = PROJECT_ROOT / "data" / "annotations"
PDF_DIR = PROJECT_ROOT / "data" / "pdfs"
DPI = 300
SCALE = DPI / 72  # PDF points to rendered pixel conversion


def detect_language(texts: list[str]) -> str:
    """Detect the dominant language from a list of text strings.

    Uses Unicode character ranges to identify CJK, Korean, Arabic, etc.
    Returns a short language code: 'en', 'ko', 'zh', 'ja', 'ar', etc.
    """
    if not texts:
        return ""

    combined = " ".join(t for t in texts if t)
    if not combined.strip():
        return ""

    # Count characters by script
    cjk = 0      # Chinese/Japanese shared
    hangul = 0   # Korean
    kana = 0     # Japanese hiragana/katakana
    arabic = 0   # Arabic
    latin = 0    # Latin alphabet

    for ch in combined:
        cp = ord(ch)
        if 0xAC00 <= cp <= 0xD7AF or 0x1100 <= cp <= 0x11FF or 0x3130 <= cp <= 0x318F:
            hangul += 1
        elif 0x4E00 <= cp <= 0x9FFF or 0x3400 <= cp <= 0x4DBF:
            cjk += 1
        elif 0x3040 <= cp <= 0x309F or 0x30A0 <= cp <= 0x30FF:
            kana += 1
        elif 0x0600 <= cp <= 0x06FF:
            arabic += 1
        elif 0x0041 <= cp <= 0x007A:
            latin += 1

    total = hangul + cjk + kana + arabic + latin
    if total == 0:
        return ""

    # Korean
    if hangul > 0 and hangul / total > 0.1:
        return "ko"
    # Japanese (has kana + CJK)
    if kana > 0 and kana / total > 0.05:
        return "ja"
    # Chinese (CJK without kana/hangul)
    if cjk > 0 and cjk / total > 0.1:
        return "zh"
    # Arabic
    if arabic > 0 and arabic / total > 0.1:
        return "ar"
    # Default to English for Latin-dominant text
    if latin / total > 0.3:
        return "en"

    return ""


def find_pdf(source_file: str, pdf_dir: Path):
    """Find the source PDF file."""
    if not source_file:
        return None

    # Direct match
    candidate = pdf_dir / source_file
    if candidate.exists():
        return candidate

    # Case-insensitive search
    for f in pdf_dir.iterdir():
        if f.is_file() and f.suffix.lower() == ".pdf":
            if f.name.lower() == source_file.lower():
                return f

    return None


def poly_to_pdf_rect(poly: list[float]) -> fitz.Rect:
    """Convert pixel polygon to PDF-coordinate Rect.

    poly = [x1,y1, x2,y2, x3,y3, x4,y4] in pixels at DPI resolution.
    PDF uses 72 DPI internally.
    """
    x1 = poly[0] / SCALE
    y1 = poly[1] / SCALE
    x2 = poly[2] / SCALE
    y2 = poly[5] / SCALE  # bottom-right y
    return fitz.Rect(x1, y1, x2, y2)


def extract_text_for_block(page: fitz.Page, det: dict) -> str:
    """Extract text from a PDF page within a bounding box."""
    poly = det.get("poly", [])
    if len(poly) != 8:
        return ""

    rect = poly_to_pdf_rect(poly)
    text = page.get_text("text", clip=rect).strip()

    # Clean up: collapse multiple spaces, normalize line breaks
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    return "\n".join(lines)


def _cluster_values(values: list[float], tolerance: float) -> list[float]:
    """Cluster numeric values and return the representative (mean) of each cluster."""
    if not values:
        return []
    values = sorted(values)
    clusters: list[list[float]] = [[values[0]]]
    for v in values[1:]:
        if v - clusters[-1][-1] <= tolerance:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [sum(c) / len(c) for c in clusters]


def _assign_to_nearest(value: float, anchors: list[float]) -> int:
    """Return the index of the nearest anchor to value."""
    best = 0
    best_dist = abs(value - anchors[0])
    for i, a in enumerate(anchors[1:], 1):
        d = abs(value - a)
        if d < best_dist:
            best_dist = d
            best = i
    return best


def _estimate_row_tolerance(words: list) -> float:
    """Estimate row clustering tolerance from word heights."""
    if not words:
        return 3.0
    heights = [w[3] - w[1] for w in words]
    avg_h = sum(heights) / len(heights)
    return max(avg_h * 0.4, 2.0)


def _premerge_currency(words: list) -> list:
    """Pre-merge currency symbols with adjacent numbers.

    In financial PDFs, '$' is often a separate word from the number.
    Merge '$' + '62,436' into a single word '$ 62,436' so column
    gap detection isn't confused by the tiny gap between them.
    Also handles '(' as in '$(18,575)'.
    """
    if not words:
        return words

    CURRENCY_SYMBOLS = {"$", "€", "£", "¥", "$(", "("}
    MAX_MERGE_GAP = 8.0  # pt — max gap to merge currency with number

    ws = sorted(words, key=lambda w: (w[1], w[0]))
    merged = []
    skip = set()

    for i, w in enumerate(ws):
        if i in skip:
            continue
        text = w[4].strip()
        if text in CURRENCY_SYMBOLS and i + 1 < len(ws):
            nw = ws[i + 1]
            # Same row (y overlap) and small horizontal gap
            y_overlap = min(w[3], nw[3]) - max(w[1], nw[1])
            gap = nw[0] - w[2]
            if y_overlap > 0 and 0 <= gap <= MAX_MERGE_GAP:
                # Merge into one word
                merged_w = (
                    w[0],           # x0 from currency
                    min(w[1], nw[1]),
                    nw[2],          # x1 from number
                    max(w[3], nw[3]),
                    text + " " + nw[4],
                    w[5], w[6], w[7],
                )
                merged.append(merged_w)
                skip.add(i + 1)
                continue
        merged.append(w)

    return merged


def _find_column_boundaries(words: list, rect: fitz.Rect) -> list[float]:
    """Find column boundary x-positions using cross-row voting.

    Instead of a single gap threshold, this looks at where gaps
    consistently appear across multiple rows. An x-position that has
    a gap in many rows is a column boundary.

    Returns a sorted list of x-positions where columns split.
    """
    if len(words) < 2:
        return []

    ws = sorted(words, key=lambda w: (w[1], w[0]))

    # Group into rows
    row_tol = _estimate_row_tolerance(ws)
    rows: list[list] = [[ws[0]]]
    for w in ws[1:]:
        mid_prev = (rows[-1][-1][1] + rows[-1][-1][3]) / 2
        mid_curr = (w[1] + w[3]) / 2
        if abs(mid_curr - mid_prev) <= row_tol:
            rows[-1].append(w)
        else:
            rows.append([w])

    if len(rows) < 2:
        return []

    # Determine minimum gap to consider (skip normal word spacing)
    # Collect all gaps; word gaps are typically < 5pt
    all_gaps = []
    for row in rows:
        rs = sorted(row, key=lambda w: w[0])
        for i in range(len(rs) - 1):
            g = rs[i + 1][0] - rs[i][2]
            if g > 0.5:
                all_gaps.append(g)

    if not all_gaps:
        return []

    # Find the word-gap baseline: gaps that appear most frequently
    # are likely word spacing. Use the 25th percentile as the cutoff.
    all_gaps.sort()
    p25 = all_gaps[len(all_gaps) // 4] if len(all_gaps) >= 4 else all_gaps[0]
    min_col_gap = max(p25 * 2.5, 6.0)  # column gap must be > 2.5x word gap

    # For each row, find gap midpoints above the threshold
    gap_x_positions: list[float] = []
    for row in rows:
        rs = sorted(row, key=lambda w: w[0])
        for i in range(len(rs) - 1):
            gap = rs[i + 1][0] - rs[i][2]
            if gap >= min_col_gap:
                # Record the midpoint of this gap
                gap_x = (rs[i][2] + rs[i + 1][0]) / 2
                gap_x_positions.append(gap_x)

    if not gap_x_positions:
        return []

    # Cluster the gap x-positions
    x_tol = rect.width * 0.03  # 3% of table width
    x_tol = max(x_tol, 10.0)
    boundary_clusters = _cluster_values(gap_x_positions, x_tol)

    # Vote: only keep boundaries that appear in a significant fraction of rows
    min_votes = max(2, len(rows) * 0.25)
    confirmed = []
    for bx in boundary_clusters:
        votes = sum(1 for gx in gap_x_positions if abs(gx - bx) <= x_tol)
        if votes >= min_votes:
            confirmed.append(bx)

    return sorted(confirmed)


def extract_table_html(page: fitz.Page, det: dict) -> str:
    """Extract table structure as HTML from a PDF page region.

    Strategy:
    1. Try PyMuPDF's built-in find_tables() first (works on ruled tables).
    2. If that fails, fall back to word-position clustering:
       - Get all words with coordinates from the region
       - Cluster by y-midpoint → rows
       - Within each row, detect column gaps → cells
       - Align cells across rows → columns
       - Output OmniDocBench-compatible HTML
    """
    poly = det.get("poly", [])
    if len(poly) != 8:
        return ""

    rect = poly_to_pdf_rect(poly)

    # --- Attempt 1: PyMuPDF built-in table finder ---
    tabs = page.find_tables(clip=rect)
    if tabs and len(tabs.tables) > 0:
        table = tabs[0]
        rows = table.extract()
        if rows and len(rows) > 1:
            parts = ['<table border="1">']
            for row in rows:
                parts.append("<tr>")
                for cell in row:
                    parts.append(f"<td>{(cell or '').strip()}</td>")
                parts.append("</tr>")
            parts.append("</table>")
            return "".join(parts)

    # --- Attempt 2: Word-position-based reconstruction ---
    raw_words = page.get_text("words", clip=rect)
    if not raw_words:
        return ""

    # Pre-merge currency symbols with adjacent numbers
    words = _premerge_currency(raw_words)

    # Step 1: Find column boundaries using cross-row voting
    col_boundaries = _find_column_boundaries(words, rect)

    # Step 2: Group words into rows by y-midpoint clustering
    row_tol = _estimate_row_tolerance(words)
    y_mids = [(w[1] + w[3]) / 2 for w in words]
    row_anchors = _cluster_values(y_mids, row_tol)

    if not row_anchors:
        return ""

    # Assign each word to a row
    row_buckets: dict[int, list] = {i: [] for i in range(len(row_anchors))}
    for w, ym in zip(words, y_mids):
        ri = _assign_to_nearest(ym, row_anchors)
        row_buckets[ri].append(w)

    # Sort words within each row by x
    for ri in row_buckets:
        row_buckets[ri].sort(key=lambda w: w[0])

    # Step 3: Use column boundaries to assign words to columns
    # Each word goes into the column region it falls in
    # Column regions: [rect.x0, boundary1], [boundary1, boundary2], ..., [boundaryN, rect.x1]
    col_edges = [rect.x0] + col_boundaries + [rect.x1]
    num_cols = len(col_edges) - 1

    if num_cols <= 0:
        return ""

    def word_to_col(w) -> int:
        """Assign a word to a column based on its x-midpoint."""
        mid_x = (w[0] + w[2]) / 2
        for ci in range(num_cols):
            if mid_x < col_edges[ci + 1]:
                return ci
        return num_cols - 1

    # Build grid: for each row, concatenate words per column
    grid: list[list[str]] = []
    for ri in sorted(row_buckets.keys()):
        row_cells = [""] * num_cols
        for w in row_buckets[ri]:
            ci = word_to_col(w)
            if row_cells[ci]:
                row_cells[ci] += " " + w[4]
            else:
                row_cells[ci] = w[4]
        grid.append(row_cells)

    # Step 5: Clean up
    # Remove dot leaders (". . . . .") from cell text
    dot_leader_re = re.compile(r"[\s.]{4,}")
    for row in grid:
        for ci in range(len(row)):
            row[ci] = dot_leader_re.sub("", row[ci]).strip()

    # Remove fully empty rows
    grid = [row for row in grid if any(cell for cell in row)]

    if not grid:
        return ""

    # Step 6: Generate OmniDocBench-compatible HTML
    parts = ['<table border="1">']
    for row in grid:
        parts.append("<tr>")
        for cell in row:
            parts.append(f"<td>{cell}</td>")
        parts.append("</tr>")
    parts.append("</table>")

    return "".join(parts)


def autofill_annotation(anno_path: Path, pdf_dir: Path, overwrite: bool = False) -> int:
    """Fill text for one annotation file. Returns number of fields filled."""
    with open(anno_path) as f:
        anno = json.load(f)

    source_file = anno.get("page_info", {}).get("source_file", "")
    page_no = anno.get("page_info", {}).get("page_no", 1)

    pdf_path = find_pdf(source_file, pdf_dir)
    if not pdf_path:
        log.warning("  %s: PDF not found: %s", anno_path.name, source_file)
        return 0

    doc = fitz.open(str(pdf_path))
    if page_no > doc.page_count:
        log.warning("  %s: Page %d out of range (PDF has %d pages)",
                     anno_path.name, page_no, doc.page_count)
        doc.close()
        return 0

    page = doc[page_no - 1]
    filled = 0

    for det in anno.get("layout_dets", []):
        cat = det.get("category_type", "")

        # Fill text if empty (or overwrite mode)
        if not det.get("text") or overwrite:
            text = extract_text_for_block(page, det)
            if text:
                det["text"] = text
                filled += 1

        # For tables, fill HTML if missing (or overwrite mode)
        if cat == "table" and (not det.get("html") or overwrite):
            html = extract_table_html(page, det)
            if html:
                det["html"] = html
                # Also add default table attributes if missing
                if "attribute" not in det:
                    det["attribute"] = {
                        "table_layout": "horizontal",
                        "with_span": False,
                        "line": "fewer_line",
                        "language": "table_en",
                        "include_equation": False,
                        "include_photo": False,
                        "include_background": False,
                        "with_structured_text": False,
                    }
                filled += 1

    doc.close()

    # Auto-detect language if not set
    attrs = anno.get("page_info", {}).get("attributes", {})
    if not attrs.get("language"):
        all_texts = [det.get("text", "") for det in anno.get("layout_dets", [])]
        lang = detect_language(all_texts)
        if lang:
            attrs["language"] = lang
            anno.setdefault("page_info", {}).setdefault("attributes", {})["language"] = lang

    # Set table attribute language based on page language
    _TABLE_LANG = {
        "en": "table_en", "ko": "table_korean", "zh": "table_simplified_chinese",
        "ja": "table_japanese", "ar": "table_arabic",
    }
    page_lang = anno.get("page_info", {}).get("attributes", {}).get("language", "en")
    table_lang = _TABLE_LANG.get(page_lang, "table_en")
    for det in anno.get("layout_dets", []):
        if det.get("category_type") == "table" and det.get("attribute"):
            det["attribute"]["language"] = table_lang

    # Write back
    with open(anno_path, "w") as f:
        json.dump(anno, f, indent=2, ensure_ascii=False)

    return filled


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-fill text in annotations from PDFs")
    parser.add_argument("--pdf-dir", type=Path, default=PDF_DIR,
                        help="Directory containing source PDFs")
    parser.add_argument("--doc", type=str, default=None,
                        help="Only process a specific doc_id (e.g., fiscal_page_001)")
    parser.add_argument("--overwrite", action="store_true",
                        help="Overwrite existing text fields")
    args = parser.parse_args()

    if not args.pdf_dir.exists():
        log.error("PDF directory not found: %s", args.pdf_dir)
        sys.exit(1)

    if args.doc:
        anno_files = [ANNOTATIONS_DIR / f"{args.doc}.json"]
        if not anno_files[0].exists():
            log.error("Annotation not found: %s", anno_files[0])
            sys.exit(1)
    else:
        anno_files = sorted(ANNOTATIONS_DIR.glob("*.json"))

    total_filled = 0
    for anno_path in anno_files:
        filled = autofill_annotation(anno_path, args.pdf_dir, args.overwrite)
        if filled:
            log.info("  %s: filled %d text fields", anno_path.name, filled)
        total_filled += filled

    log.info("Total: filled %d text fields across %d files", total_filled, len(anno_files))


if __name__ == "__main__":
    main()
