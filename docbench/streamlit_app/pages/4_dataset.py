"""Dataset Browser — browse files, download annotations and ground truth."""

import io
import json
import zipfile
import streamlit as st
from pathlib import Path
from lib.config import RAW_DIR, ANNOTATIONS_DIR, GT_DIR, PDF_DIR

from generate_manifest import build_manifest
from build_ground_truth import _transform_document

st.header("Dataset Browser")

# ── Summary metrics ──
manifest = build_manifest()

c1, c2, c3 = st.columns(3)
c1.metric("Total Documents", manifest["total_documents"])
c2.metric("Annotated", manifest["annotated"])
c3.metric("Unannotated", manifest["unannotated"])

# ── Documents table ──
st.subheader("Documents")
if manifest["documents"]:
    st.dataframe(
        manifest["documents"],
        column_config={
            "image": "Image File",
            "source_file": "Source PDF",
            "annotated": st.column_config.CheckboxColumn("Annotated"),
            "block_count": "Blocks",
            "language": "Language",
        },
        use_container_width=True,
        hide_index=True,
    )
else:
    st.info("No documents registered yet.")

# ── Build Ground Truth ──
st.subheader("Build Ground Truth")

anno_files = sorted(ANNOTATIONS_DIR.glob("*.json")) if ANNOTATIONS_DIR.exists() else []
annotated_files = []
for f in anno_files:
    try:
        with open(f) as fh:
            anno = json.load(fh)
        if anno.get("layout_dets"):
            lang = anno.get("page_info", {}).get("attributes", {}).get("language", "")
            blocks = len(anno["layout_dets"])
            annotated_files.append({
                "path": f,
                "name": f.stem,
                "blocks": blocks,
                "language": lang,
            })
    except (json.JSONDecodeError, KeyError):
        pass

if annotated_files:
    all_names = [af["name"] for af in annotated_files]

    select_mode = st.radio(
        "Document selection",
        ["All documents", "Select specific documents"],
        horizontal=True,
    )

    if select_mode == "All documents":
        selected = all_names
    else:
        selected = []
        for af in annotated_files:
            checked = st.checkbox(
                f"{af['name']}  ({af['blocks']} blocks, {af['language'] or '?'})",
                value=True,
                key=f"gt_sel_{af['name']}",
            )
            if checked:
                selected.append(af["name"])

    st.caption(f"{len(selected)} of {len(annotated_files)} document(s) selected")

    if st.button("Build Ground Truth", type="primary", disabled=len(selected) == 0):
        selected_set = set(selected)
        pages = []
        for af in annotated_files:
            if af["name"] not in selected_set:
                continue
            try:
                with open(af["path"]) as fh:
                    anno = json.load(fh)
                pages.append(_transform_document(anno))
            except Exception:
                pass

        GT_DIR.mkdir(parents=True, exist_ok=True)
        gt_path = GT_DIR / "docbench_gt.json"
        with open(gt_path, "w") as fh:
            json.dump(pages, fh, indent=2, ensure_ascii=False)

        total_blocks = sum(len(p.get("layout_dets", [])) for p in pages)
        st.success(f"Built ground truth: {len(pages)} page(s), {total_blocks} blocks")
else:
    st.info("No annotated documents found. Run the pipeline first.")

# ── Downloads ──
st.subheader("Downloads")

tab_gt, tab_annos, tab_archive = st.tabs(["Ground Truth", "Annotations", "Full Archive"])

with tab_gt:
    gt_file = GT_DIR / "docbench_gt.json"
    if gt_file.exists():
        data = gt_file.read_text()
        pages = json.loads(data)
        blocks = sum(len(p.get("layout_dets", [])) for p in pages)
        st.write(f"**{len(pages)} pages**, **{blocks} blocks** (OmniDocBench format)")
        st.download_button(
            "Download docbench_gt.json",
            data,
            file_name="docbench_gt.json",
            mime="application/json",
        )
    else:
        st.info("Ground truth not yet built. Run the pipeline first.")

with tab_annos:
    if anno_files:
        for f in anno_files:
            col_name, col_btn = st.columns([3, 1])
            col_name.text(f.name)
            col_btn.download_button(
                "Download",
                f.read_text(),
                file_name=f.name,
                mime="application/json",
                key=f"dl_{f.stem}",
            )
    else:
        st.info("No annotation files found.")

with tab_archive:
    if st.button("Generate Full Archive (.zip)"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for d in [ANNOTATIONS_DIR, GT_DIR, RAW_DIR]:
                if not d.exists():
                    continue
                for f in sorted(d.iterdir()):
                    if f.is_file() and f.name != ".gitkeep":
                        zf.write(f, f"docbench/{d.name}/{f.name}")
        st.download_button(
            "Download docbench_dataset.zip",
            buf.getvalue(),
            file_name="docbench_dataset.zip",
            mime="application/zip",
        )
