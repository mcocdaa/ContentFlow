.PHONY: lint format-check typecheck test check clean

LINT_TARGETS := cli.py core/ config/ tests/ .agents/skills/bilibili-viral-studio/scripts/schedule_after_queue.py

lint:
	ruff check $(LINT_TARGETS)

format-check:
	ruff format --check .

typecheck:
	mypy $(LINT_TARGETS)

test:
	pytest -v

check: lint format-check typecheck test

clean:
	rm -rf .pytest_cache .mypy_cache .ruff_cache build dist *.egg-info __pycache__ core/__pycache__ config/__pycache__ tests/__pycache__ scripts/__pycache__ .agents/skills/bilibili-viral-studio/scripts/__pycache__
