"""Pipeline Workflow — step-by-step execution of the full pipeline."""

import json
import streamlit as st
from pathlib import Path
from lib.config import (
    LS_CONTAINER, LS_PROJECT_ID, ANNOTATIONS_DIR, EXPORTS_DIR,
    GT_DIR, RAW_DIR, PDF_DIR, IMAGE_EXTENSIONS, LABEL_STUDIO_EXTERNAL_URL,
)
from lib.docker_utils import get_ls_task_stats

from import_labelstudio import import_images, get_existing_images, _ls_filename
from export_labelstudio import export_from_docker
from convert_labelstudio import convert_task
from autofill_text import autofill_annotation
from validate_dataset import (
    ValidationResult, validate_annotation_logic,
    validate_annotation_schema, load_schema,
)
from build_ground_truth import _transform_document

st.header("Pipeline Workflow")

# ── Visual step indicators ──
cols = st.columns(5)
step_labels = [
    ("1", "Register"),
    ("2", "Import to LS"),
    ("3", "Annotate"),
    ("4", "Run Pipeline"),
    ("5", "Ground Truth"),
]
for col, (num, name) in zip(cols, step_labels):
    col.markdown(f"**Step {num}:** {name}")

st.divider()

# ── Step 1: Registration status ──
with st.expander("Step 1: Registration Status", expanded=False):
    images = sorted(
        p for p in RAW_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    ) if RAW_DIR.exists() else []
    annos = sorted(ANNOTATIONS_DIR.glob("*.json")) if ANNOTATIONS_DIR.exists() else []
    c1, c2 = st.columns(2)
    c1.metric("Page Images", len(images))
    c2.metric("Annotation Skeletons", len(annos))
    if not images:
        st.warning("No images registered. Go to **Upload & Register** first.")

# ── Step 2: Import to Label Studio ──
with st.expander("Step 2: Import to Label Studio", expanded=False):
    if st.button("Import New Images"):
        with st.status("Importing...", expanded=True) as status:
            try:
                existing = get_existing_images(LS_CONTAINER, LS_PROJECT_ID)
                to_import = [
                    img for img in images
                    if _ls_filename(img.name) not in existing
                ]
                if not to_import:
                    status.update(label="All images already imported", state="complete")
                else:
                    st.write(f"Importing {len(to_import)} image(s)...")
                    count = import_images(LS_CONTAINER, LS_PROJECT_ID, to_import)
                    status.update(label=f"Imported {count} task(s)", state="complete")
                    st.info("Restart Label Studio to pick up new tasks: "
                            "`docker compose restart label-studio`")
            except (SystemExit, Exception) as e:
                status.update(label="Import failed", state="error")
                st.error(str(e))

# ── Step 3: Annotation status ──
with st.expander("Step 3: Annotation Status", expanded=False):
    if st.button("Check Annotation Progress"):
        stats = get_ls_task_stats(LS_CONTAINER, LS_PROJECT_ID)
        st.session_state["ls_stats"] = stats

    stats = st.session_state.get("ls_stats")
    if stats:
        if "error" in stats:
            st.error(f"Could not query Label Studio: {stats['error']}")
        else:
            c1, c2, c3 = st.columns(3)
            c1.metric("Total Tasks", stats["total"])
            c2.metric("Submitted", stats["submitted"])
            c3.metric("Pending", stats["pending"])
            if stats["pending"] > 0:
                st.warning(
                    f"{stats['pending']} task(s) still need annotation."
                )
            st.link_button("Open Label Studio", LABEL_STUDIO_EXTERNAL_URL)

# ── Step 4 & 5: Run pipeline ──
with st.expander("Step 4-5: Run Full Pipeline", expanded=True):
    st.markdown(
        "Runs: **Export** -> **Convert** -> **Autofill** -> **Validate** -> **Build GT**"
    )

    if st.button("Run Full Pipeline", type="primary"):
        overall = st.status("Running pipeline...", expanded=True)

        # 4a: Export
        overall.write("**1/5 — Exporting annotations from Label Studio...**")
        try:
            tasks = export_from_docker(LS_CONTAINER)
        except (SystemExit, Exception) as e:
            overall.update(label="Export failed", state="error")
            st.error(f"Export failed: {e}")
            st.stop()

        if not tasks:
            overall.update(label="No submitted annotations found", state="error")
            st.warning("Submit annotations in Label Studio first.")
            st.stop()

        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        export_path = EXPORTS_DIR / "ls_export.json"
        with open(export_path, "w") as f:
            json.dump(tasks, f, indent=2, ensure_ascii=False)
        overall.write(f"   Exported {len(tasks)} annotated task(s)")

        # 4b: Convert
        overall.write("**2/5 — Converting to DocBench format...**")
        converted = 0
        total_blocks = 0
        for task in tasks:
            try:
                anno = convert_task(task)
            except Exception:
                anno = None
            if anno:
                out_path = ANNOTATIONS_DIR / f"{anno['doc_id']}.json"
                with open(out_path, "w") as f:
                    json.dump(anno, f, indent=2, ensure_ascii=False)
                converted += 1
                total_blocks += len(anno.get("layout_dets", []))
        overall.write(f"   Converted {converted} document(s), {total_blocks} blocks")

        # 4c: Autofill
        overall.write("**3/5 — Auto-filling text from PDFs...**")
        total_filled = 0
        anno_files = sorted(ANNOTATIONS_DIR.glob("*.json"))
        for anno_path in anno_files:
            try:
                filled = autofill_annotation(anno_path, PDF_DIR)
                total_filled += filled
            except Exception:
                pass
        overall.write(f"   Filled {total_filled} text field(s)")

        # 4d: Validate
        overall.write("**4/5 — Validating dataset...**")
        result = ValidationResult()
        try:
            schema = load_schema()
        except Exception:
            schema = {}

        for anno_path in anno_files:
            try:
                with open(anno_path) as f:
                    anno = json.load(f)
                if schema:
                    validate_annotation_schema(anno, schema, anno_path.name, result)
                validate_annotation_logic(anno, anno_path.name, result)
            except json.JSONDecodeError:
                result.error(f"{anno_path.name}: Invalid JSON")

        if result.errors:
            overall.write(
                f"   {len(result.errors)} error(s), {len(result.warnings)} warning(s)"
            )
            for err in result.errors:
                st.error(err)
        else:
            overall.write(f"   Passed ({len(result.warnings)} warning(s))")

        # 4e: Build GT
        overall.write("**5/5 — Building ground truth...**")
        pages = []
        for anno_path in anno_files:
            try:
                with open(anno_path) as f:
                    anno = json.load(f)
                if anno.get("layout_dets"):
                    pages.append(_transform_document(anno))
            except Exception:
                pass

        GT_DIR.mkdir(parents=True, exist_ok=True)
        gt_path = GT_DIR / "docbench_gt.json"
        with open(gt_path, "w") as f:
            json.dump(pages, f, indent=2, ensure_ascii=False)

        gt_blocks = sum(len(p.get("layout_dets", [])) for p in pages)
        overall.write(f"   Ground truth: {len(pages)} page(s), {gt_blocks} blocks")

        overall.update(label="Pipeline complete!", state="complete")
