"""Upload & Register — PDF upload, rendering to images, skeleton creation."""

import streamlit as st
from pathlib import Path
from lib.config import PDF_DIR, RAW_DIR, ANNOTATIONS_DIR

from register_document import register_pdf

st.header("Upload & Register Documents")

st.markdown(
    "Upload PDF files to register them in the dataset. "
    "Each PDF is rendered to page images at 300 DPI and "
    "skeleton annotation JSONs are created."
)

uploaded_files = st.file_uploader(
    "Choose PDF files", type=["pdf"], accept_multiple_files=True,
)

if uploaded_files and st.button("Register All", type="primary"):
    PDF_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    ANNOTATIONS_DIR.mkdir(parents=True, exist_ok=True)

    total_pages = 0

    for uploaded in uploaded_files:
        with st.status(f"Processing {uploaded.name}...", expanded=True) as status:
            pdf_path = PDF_DIR / uploaded.name
            st.write(f"Saving to `data/pdfs/{uploaded.name}`")
            pdf_path.write_bytes(uploaded.getvalue())

            st.write("Rendering pages at 300 DPI...")
            try:
                count = register_pdf(pdf_path)
                total_pages += count
                status.update(
                    label=f"{uploaded.name}: {count} new page(s)",
                    state="complete",
                )
            except Exception as e:
                status.update(label=f"{uploaded.name}: Error", state="error")
                st.error(str(e))

    if total_pages:
        st.success(
            f"Registered {total_pages} new page(s) "
            f"across {len(uploaded_files)} PDF(s)."
        )
        st.info("Next: go to **Pipeline Workflow** to import into Label Studio.")

# ── Current state ──
st.divider()
st.subheader("Registered Files")

col1, col2 = st.columns(2)
with col1:
    images = sorted(
        p.name for p in RAW_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg"}
    ) if RAW_DIR.exists() else []
    st.metric("Page Images", len(images))
    if images:
        with st.expander("Image list"):
            for name in images:
                st.text(name)

with col2:
    pdfs = sorted(
        p.name for p in PDF_DIR.iterdir() if p.suffix.lower() == ".pdf"
    ) if PDF_DIR.exists() else []
    st.metric("Source PDFs", len(pdfs))
    if pdfs:
        with st.expander("PDF list"):
            for name in pdfs:
                st.text(name)
