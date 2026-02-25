"""Centralized configuration — env vars, paths, and sys.path setup."""

import os
import sys
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────
PROJECT_ROOT = Path(os.getenv("DOCBENCH_PROJECT_ROOT", "/workspace"))
SCRIPTS_DIR = PROJECT_ROOT / "scripts"
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PDF_DIR = DATA_DIR / "pdfs"
ANNOTATIONS_DIR = DATA_DIR / "annotations"
EXPORTS_DIR = DATA_DIR / "exports"
GT_DIR = DATA_DIR / "ground_truth"
SCHEMAS_DIR = PROJECT_ROOT / "schemas"

# ── sys.path: make existing scripts importable ─────────────────────
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# ── Service URLs ───────────────────────────────────────────────────
LABEL_STUDIO_URL = os.getenv("LABEL_STUDIO_URL", "http://label-studio:8080")
LABEL_STUDIO_EXTERNAL_URL = os.getenv("LABEL_STUDIO_EXTERNAL_URL", "http://localhost:8080")
ML_BACKEND_URL = os.getenv("ML_BACKEND_URL", "http://ml-backend:9090")
PADDLEOCR_URL = os.getenv("PADDLEOCR_URL", "http://parser_paddleocr:8100")
PADDLEOCR_EXTERNAL_URL = os.getenv("PADDLEOCR_EXTERNAL_URL", "http://localhost:17000")

# ── Docker container names ─────────────────────────────────────────
LS_CONTAINER = os.getenv("LS_CONTAINER", "docbench-label-studio-1")
LS_PROJECT_ID = int(os.getenv("LS_PROJECT_ID", "1"))

# ── Image extensions ───────────────────────────────────────────────
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".tiff", ".tif", ".bmp", ".webp"}

# ── Category colors (matching Label Studio template) ───────────────
CATEGORY_COLORS = {
    "title": "#FF6B6B",
    "text_block": "#4ECDC4",
    "table": "#45B7D1",
    "figure": "#96CEB4",
    "figure_caption": "#FFEAA7",
    "table_caption": "#DDA0DD",
    "equation_isolated": "#98D8C8",
    "header": "#F7DC6F",
    "footer": "#BB8FCE",
    "page_number": "#AED6F1",
    "code_txt": "#F1948A",
    "reference": "#D5DBDB",
    "list_item": "#A3E4D7",
    "page_footnote": "#FAD7A0",
}
