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
	git checkout main -- src/ tests/ examples/ docs/ .github/ .pre-commit-hooks.yaml LICENSE pyproject.toml README.md CHANGELOG.md .gitignore Makefile
	@if [ -d scripts ]; then git rm -r --ignore-unmatch scripts/ 2>/dev/null || true; fi
	@if [ -d catalog ]; then git rm -r --ignore-unmatch catalog/ 2>/dev/null || true; fi
	@if [ -d docs/project ]; then git rm -r --ignore-unmatch docs/project/ 2>/dev/null || true; fi
	@git rm -f --ignore-unmatch docs/SHIPPING_MANIFEST.md notes.md schema.py schema_v1_explicit.json schema_v2_unified.json tableau_cloud.example.yaml uv.lock 2>/dev/null || true
	@if git status --porcelain | grep -q .; then \
		git add -A && git commit -m "chore(release): sync shippable surface from main [$(shell git rev-parse --short main)]"; \
		echo "==> release/v0.1 successfully synchronized with main."; \
	else \
		echo "==> release/v0.1 is already up to date with main."; \
	fi
	git checkout main
