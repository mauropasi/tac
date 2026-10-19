.PHONY: test validate sync-release

PYTHON ?= python3

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover tests

validate:
	PYTHONPATH=src $(PYTHON) -m tac.cli validate examples/sample_datasource.yaml
	PYTHONPATH=src $(PYTHON) -m tac.cli validate examples/superstore.yaml

sync-release: test
	@echo "==> Synchronizing shippable surface from main to release/v0.1..."
	@git diff-index --quiet HEAD -- || { echo "Error: working directory has uncommitted changes"; exit 1; }
	@CURRENT_BRANCH=$$(git rev-parse --abbrev-ref HEAD); \
	if [ "$$CURRENT_BRANCH" != "main" ]; then \
		echo "Error: sync-release must be run from 'main' (currently on $$CURRENT_BRANCH)"; exit 1; \
	fi
	git checkout release/v0.1
	git checkout main -- src/ tests/ examples/ docs/schema_reference.md docs/architecture.md .github/ LICENSE pyproject.toml README.md CHANGELOG.md .gitignore Makefile
	@git rm -rf --ignore-unmatch .pre-commit-hooks.yaml scripts catalog docs/project docs/SEMANTIC_SPECIFICATION.md docs/architecture_and_design.md docs/yaml_specification_schema.md docs/datasource_architecture_decisions.md docs/dsl_architecture_decision_synthesis.md docs/ecosystem_and_market_landscape.md docs/implementation_plan.md docs/tableau_schema_deep_dive.md docs/SHIPPING_MANIFEST.md docs/legacy_tableau_formats_reference.md notes.md schema.py schema_v1_explicit.json schema_v2_unified.json tableau_cloud.example.yaml uv.lock 2>/dev/null || true
	@if git status --porcelain | grep -q .; then \
		git add -A && git commit -m "chore(release): sync shippable surface from main [$(shell git rev-parse --short main)]"; \
		echo "==> release/v0.1 successfully synchronized with main."; \
	else \
		echo "==> release/v0.1 is already up to date with main."; \
	fi
	git checkout main
