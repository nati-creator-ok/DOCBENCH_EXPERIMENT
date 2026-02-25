PYTHON ?= /home/kisa/miniconda3/bin/python3

.PHONY: help register validate manifest import export ground-truth pipeline label-studio streamlit build clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# ── Local commands (no Docker needed) ──────────────────────────────

register: ## Register PDFs/images: make register FILE=path/to/doc.pdf
	$(PYTHON) scripts/register_document.py $(FILE)

register-batch: ## Register all files in a folder: make register-batch DIR=path/to/folder
	$(PYTHON) scripts/register_document.py $(DIR) --batch

validate: ## Validate dataset integrity
	$(PYTHON) scripts/validate_dataset.py

validate-strict: ## Validate with warnings as errors
	$(PYTHON) scripts/validate_dataset.py --strict

manifest: ## Generate dataset manifest
	$(PYTHON) scripts/generate_manifest.py

import: ## Import images from data/raw/ into Label Studio
	$(PYTHON) scripts/import_labelstudio.py

export: ## Export annotations from Label Studio
	$(PYTHON) scripts/export_labelstudio.py

ground-truth: ## Build merged ground-truth JSON (OmniDocBench-compatible)
	$(PYTHON) scripts/build_ground_truth.py --annotated-only

ground-truth-all: ## Build ground-truth including unannotated docs
	$(PYTHON) scripts/build_ground_truth.py

pipeline: ## Full pipeline: export → convert → autofill → validate → build GT
	$(PYTHON) scripts/export_labelstudio.py
	$(PYTHON) scripts/convert_labelstudio.py data/exports/ls_export.json
	$(PYTHON) scripts/autofill_text.py
	$(PYTHON) scripts/validate_dataset.py
	$(PYTHON) scripts/build_ground_truth.py --annotated-only

# ── Docker commands ────────────────────────────────────────────────

build: ## Build the Docker image
	docker compose build docbench

label-studio: ## Start Label Studio + ML backend
	docker compose up -d label-studio ml-backend
	@echo "Label Studio running at http://localhost:8080"
	@echo "ML Backend running at http://localhost:9090"

label-studio-stop: ## Stop Label Studio + ML backend
	docker compose down label-studio ml-backend

streamlit: ## Start Streamlit UI
	docker compose up -d streamlit
	@echo "Streamlit UI running at http://localhost:8501"

streamlit-stop: ## Stop Streamlit UI
	docker compose stop streamlit

all-services: ## Start all services (LS + ML + Streamlit)
	docker compose up -d label-studio ml-backend streamlit
	@echo "Label Studio: http://localhost:8080"
	@echo "ML Backend:   http://localhost:9090"
	@echo "Streamlit UI: http://localhost:8501"

docker-register: ## Register via Docker: make docker-register FILE=/workspace/data/raw/doc.pdf
	docker compose run --rm docbench scripts/register_document.py $(FILE)

docker-validate: ## Validate via Docker
	docker compose run --rm docbench scripts/validate_dataset.py

docker-ground-truth: ## Build ground-truth via Docker
	docker compose run --rm docbench scripts/build_ground_truth.py --annotated-only

# ── Maintenance ────────────────────────────────────────────────────

clean: ## Remove generated files (keeps raw data and annotations)
	rm -f data/manifest.json
	rm -rf data/ground_truth/
	rm -rf data/exports/
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
