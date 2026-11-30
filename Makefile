.PHONY: test validate

PYTHON ?= python3

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -p "test_*.py"

validate:
	PYTHONPATH=src $(PYTHON) -m tac.cli validate examples/compile/sample_datasource.yaml
	PYTHONPATH=src $(PYTHON) -m tac.cli validate examples/compile/superstore.yaml
	PYTHONPATH=src $(PYTHON) -m tac.cli validate examples/compile/unpacked_datasource
	PYTHONPATH=src $(PYTHON) -m tac.cli validate examples/compile/unpacked_superstore
