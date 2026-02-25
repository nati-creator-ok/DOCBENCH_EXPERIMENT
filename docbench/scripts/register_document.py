#!/usr/bin/env python3
"""Register a new document (PDF or image) into the dataset.

Usage:
    python scripts/register_document.py path/to/document.pdf
    python scripts/register_document.py path/to/page.png --source-file report.pdf --page-no 3
    python scripts/register_document.py /folder/of/pdfs/ --batch

Copies files into data/raw/ and creates skeleton annotation JSONs
in data/annotations/.  PDF pages are rendered at 300 DPI via PyMuPDF.
"""

import argparse
import json
import logging
import shutil
import sys
from pathlib import Path

import fitz  # PyMuPDF

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
ANNOTATIONS_DIR = PROJECT_ROOT / "data" / "annotations"

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}
DPI = 300


def get_image_dimensions(path: Path) -> tuple[int, int]:
    """Get image width and height via PyMuPDF."""
    doc = fitz.open(str(path))
    page = doc[0]
    pix = page.get_pixmap()
    w, h = pix.width, pix.height
    doc.close()
    return w, h


def get_image_dimensions_simple(path: Path) -> tuple[int, int]:
    """Get dimensions for a raster image file."""
    try:
        doc = fitz.open(str(path))
        # For images opened via fitz, load as a page
        if doc.page_count > 0:
            page = doc[0]
            rect = page.rect
            doc.close()
            return int(rect.width), int(rect.height)
        doc.close()
    except Exception:
        pass
    return 0, 0


def pdf_to_images(pdf_path: Path, dpi: int = DPI) -> list[dict]:
    """Render each PDF page to PNG. Returns list of {path, width, height, page_no}."""
    doc = fitz.open(str(pdf_path))
    results = []
    zoom = dpi / 72
    mat = fitz.Matrix(zoom, zoom)

    for page_no in range(doc.page_count):
        page = doc[page_no]
        pix = page.get_pixmap(matrix=mat)
        stem = f"{pdf_path.stem}_page_{page_no + 1:03d}"
        out_path = RAW_DIR / f"{stem}.png"
        pix.save(str(out_path))
        results.append({
            "path": out_path,
            "width": pix.width,
            "height": pix.height,
            "page_no": page_no + 1,
        })

    doc.close()
    return results


def create_skeleton_annotation(
    image_name: str, source_file: str, page_no: int, width: int, height: int,
) -> dict:
    """Create an empty annotation skeleton for a single page."""
    return {
        "doc_id": Path(image_name).stem,
        "page_info": {
            "image_path": image_name,
            "source_file": source_file,
            "page_no": page_no,
            "width": width,
            "height": height,
            "attributes": {
                "data_source": "",
                "language": "",
                "layout": "",
                "special_issues": [],
            },
        },
        "layout_dets": [],
        "relations": [],
    }


def register_page(image_name: str, source_file: str, page_no: int,
                   width: int, height: int) -> bool:
    """Write skeleton annotation. Returns True if new, False if skipped."""
    anno_path = ANNOTATIONS_DIR / f"{Path(image_name).stem}.json"
    if anno_path.exists():
        log.info("  Skipping (annotation exists): %s", image_name)
        return False

    skeleton = create_skeleton_annotation(image_name, source_file, page_no, width, height)
    with open(anno_path, "w") as f:
        json.dump(skeleton, f, indent=2, ensure_ascii=False)

    log.info("  Registered: %s  (%dx%d)", image_name, width, height)
    return True


def register_pdf(pdf_path: Path) -> int:
    """Convert PDF to page images and register each. Returns count of new pages."""
    log.info("Processing PDF: %s", pdf_path.name)
    pages = pdf_to_images(pdf_path)
    log.info("  Rendered %d pages at %d DPI", len(pages), DPI)

    registered = 0
    for p in pages:
        if register_page(p["path"].name, pdf_path.name, p["page_no"],
                         p["width"], p["height"]):
            registered += 1
    return registered


def register_image(image_path: Path, source_file: str, page_no: int) -> int:
    """Copy an image into data/raw/ and register it. Returns 1 if new, 0 if skipped."""
    dest = RAW_DIR / image_path.name
    if not dest.exists():
        shutil.copy2(image_path, dest)

    w, h = get_image_dimensions_simple(dest)
    return 1 if register_page(dest.name, source_file, page_no, w, h) else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Register documents into the dataset")
    parser.add_argument("path", type=Path, help="Path to PDF, image, or directory (with --batch)")
    parser.add_argument("--source-file", type=str, default=None,
                        help="Original source filename (auto-detected for PDFs)")
    parser.add_argument("--page-no", type=int, default=1,
                        help="Page number (for single image registration)")
    parser.add_argument("--batch", action="store_true",
                        help="Register all PDFs and images in the given directory")
    args = parser.parse_args()

    if not args.path.exists():
        log.error("Path not found: %s", args.path)
        sys.exit(1)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ANNOTATIONS_DIR.mkdir(parents=True, exist_ok=True)

    total = 0

    if args.batch:
        if not args.path.is_dir():
            log.error("--batch requires a directory, got: %s", args.path)
            sys.exit(1)
        files = sorted(args.path.iterdir())
        pdfs = [f for f in files if f.suffix.lower() == ".pdf"]
        images = [f for f in files if f.suffix.lower() in IMAGE_EXTENSIONS]
        log.info("Batch mode: found %d PDFs, %d images", len(pdfs), len(images))
        for pdf in pdfs:
            total += register_pdf(pdf)
        for img in images:
            total += register_image(img, img.name, 1)
    elif args.path.suffix.lower() == ".pdf":
        total = register_pdf(args.path)
    elif args.path.suffix.lower() in IMAGE_EXTENSIONS:
        source = args.source_file or args.path.name
        total = register_image(args.path, source, args.page_no)
    else:
        log.error("Unsupported file type: %s", args.path.suffix)
        sys.exit(1)

    log.info("Registered %d new page(s). Annotation skeletons are in data/annotations/.", total)


if __name__ == "__main__":
    main()
