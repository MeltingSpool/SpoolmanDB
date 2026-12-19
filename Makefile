# Everything runs through uv, which creates .venv on first use and installs
# Python, Node.js and the other dependencies from pyproject.toml and uv.lock.
# The only prerequisites are uv (https://docs.astral.sh/uv/) and make.

RUN := uv run --quiet
PRETTIER := $(RUN) npx --yes prettier@3.10.2
PORT ?= 8998
TEST_PORT ?= 8999
SCRAPER ?=
DRY_RUN ?=

.DEFAULT_GOAL := help
.PHONY: help format compile validate validate-data validate-scripts web scrape

help: ## List the available commands
	@awk 'BEGIN {FS = ":.*## "} /^[a-z-]+:.*## / {printf "  make %-17s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

format: ## Format all files with Prettier and Black
	@echo "Formatting files..."
	@$(PRETTIER) --write --log-level warn .
	@$(RUN) black --quiet .

compile: ## Build filaments.json from the source files
	@$(RUN) python scripts/compile_filaments.py

validate: validate-data validate-scripts ## Run every check: your change is ready for a PR when this passes

validate-data: format compile ## Check the filament data (enough for data-only changes)
	@$(RUN) python scripts/validate.py
	@$(RUN) python scripts/audit_duplicates.py --all
	@$(RUN) python scripts/check_spoolman_compat.py --mode stable
	@echo "✓ Data is ready for a PR"

validate-scripts: format compile ## Test the scripts and the web UI
	@$(RUN) python -m pytest
	@$(RUN) node tests/test_display_name.mjs
	@$(RUN) node tests/test_explorer_security.mjs
	@$(RUN) playwright install chromium
	@$(RUN) python -m http.server $(TEST_PORT) --bind 127.0.0.1 >/dev/null 2>&1 & server=$$!; \
	trap 'kill $$server' EXIT; \
	$(RUN) python tests/browser_explorer.py --url http://127.0.0.1:$(TEST_PORT)/public/ --wait 30
	@echo "✓ Scripts and web UI pass"

web: compile ## Run the web UI at http://localhost:8998/public/
	@echo "Serving the web UI at http://localhost:$(PORT)/public/ (Ctrl+C to stop)"
	@$(RUN) python -m http.server $(PORT) --bind 127.0.0.1

scrape: ## Run a scraper: make scrape SCRAPER=<name> [DRY_RUN=1]
	@test -n "$(SCRAPER)" || { echo "Usage: make scrape SCRAPER=<name> [DRY_RUN=1]"; exit 1; }
	@$(RUN) python scripts/scraper.py $(SCRAPER) $(if $(DRY_RUN),--dry-run)
