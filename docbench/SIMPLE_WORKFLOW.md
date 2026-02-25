# DocBench Simple Workflow (One File)

## What this project does

DocBench helps you build a **ground-truth dataset** for document parsing.

In simple words:
1. You upload/register PDFs
2. Pages become images
3. Model (PaddleOCR) pre-labels boxes + text
4. Human fixes mistakes in Label Studio
5. Pipeline converts everything into final benchmark JSON

Final output:
- `data/ground_truth/docbench_gt.json`

---

## Main components

- **Label Studio (`:8080`)**: human annotation UI
- **ML Backend (`:9090`)**: adapter between Label Studio and PaddleOCR
- **PaddleOCR parser (`:8100` in parser stack)**: does layout + OCR
- **Streamlit (`:8501`)**: UI for upload + running pipeline
- **Scripts in `scripts/`**: data pipeline automation

---

## End-to-end workflow

## 1) Register documents

- Script: `scripts/register_document.py`
- Action: PDF pages render into `data/raw/*.png`
- Also creates empty annotation skeletons in `data/annotations/*.json`

## 2) Import into Label Studio

- Script: `scripts/import_labelstudio.py`
- Action: copies raw images into Label Studio storage + creates LS tasks

## 3) Pre-annotation from model

- Label Studio calls ML backend `/predict`
- ML backend sends image to PaddleOCR `/parse`
- PaddleOCR returns detected blocks + OCR text
- ML backend converts to Label Studio rectangle/text format

Files:
- `ml_backend/app.py`
- `ml_backend/convert.py`

## 4) Human correction

Annotator verifies and fixes:
- wrong box positions
- wrong labels (`title`, `table`, `text_block`, etc.)
- wrong OCR text
- missing/extra regions

Then clicks **Submit** in Label Studio.

## 5) Build dataset (pipeline)

`make pipeline` runs:
1. `scripts/export_labelstudio.py` (export submitted annotations)
2. `scripts/convert_labelstudio.py` (LS format -> DocBench format)
3. `scripts/autofill_text.py` (fill missing text from PDF when possible)
4. `scripts/validate_dataset.py` (schema + logic checks)
5. `scripts/build_ground_truth.py --annotated-only` (final GT JSON)

---

## What happens to human corrections today

Today, corrections are included in final annotation JSON and ground truth.

But there is **no automatic correction log + retraining loop** yet.

---

## How to add: “every human correction auto-records and model retrains itself”

Keep it minimal:

## A) Record correction pairs automatically

Create a new script, for example:
- `scripts/build_corrections.py`

Input:
- model prediction (before human edit)
- final submitted human annotation

Output (append-only):
- `data/corrections/corrections.jsonl`

Each JSONL row can store:
- `task_id`, `doc_id`, `page_no`, `timestamp`
- `pred_regions` (model)
- `human_regions` (final)
- `diff_summary` (added/removed/changed text/changed label)

Run this script right after `export_labelstudio.py` in pipeline.

## B) Trigger training job from corrections

Add a trainer script, for example:
- `scripts/train_from_corrections.py`

Logic:
1. Check how many new corrections since last train
2. If below threshold (ex: 100), skip
3. If above threshold, build train/val set and start training job
4. Save metadata to `data/corrections/train_state.json`

Metadata should include:
- `last_trained_correction_id`
- `last_model_version`
- `last_trained_at`

## C) Auto-deploy latest model version

After successful training:
- update parser service model path/version
- restart parser container (or hot-swap model if supported)
- ML backend returns new `model_version`

## D) Keep human safety gate

Recommended simple guard:
- new model only becomes active if validation metric >= current metric
- otherwise keep previous model

---

## Minimal command flow after this change

1. Annotator submits corrections in Label Studio
2. `make pipeline` exports latest labels
3. `build_corrections.py` appends correction logs
4. `train_from_corrections.py` checks threshold
5. If enough new data: retrain + validate + deploy
6. Next tasks use improved model predictions automatically

---

## Practical note

In this repo, training is not implemented in `ml_backend` yet (it is an adapter).  
So “self-train” should call a training pipeline in your PaddleOCR/parser stack, then update that service model version.