.PHONY: dev test test-live coverage lint docs build clean clean-build clean-pyc help

PYTHON ?= python3

help:
	@echo "dev         - install package editable with dev dependencies"
	@echo "test        - run unit tests"
	@echo "test-live   - run opt-in live YouTube E2E tests"
	@echo "coverage    - run unit tests with coverage"
	@echo "lint        - run ruff on pytube and tests"
	@echo "docs        - build multi-language Sphinx HTML docs"
	@echo "build       - build sdist and wheel into dist/"
	@echo "clean       - remove build, test, coverage, and Python artifacts"

dev:
	# uv-created venvs have no pip.
	$(PYTHON) -m pip --version >/dev/null 2>&1 || $(PYTHON) -m ensurepip
	$(PYTHON) -m pip install --upgrade pip
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest

test-live:
	$(PYTHON) -m pytest -m live -v

coverage:
	$(PYTHON) -m coverage run -m pytest
	$(PYTHON) -m coverage report

lint:
	$(PYTHON) -m ruff check pytube tests

docs:
	$(PYTHON) -m sphinx -b html docs docs/_build/html
	@for lang in es pt_BR zh_CN; do \
		$(PYTHON) -m sphinx -b html -D language="$$lang" -D html_baseurl="https://pytube.github.io/pytube/$$lang/" docs "docs/_build/html/$$lang" || exit 1; \
	done

build: clean-build
	$(PYTHON) -m build

clean: clean-build clean-pyc

clean-build:
	rm -fr build/ dist/ .eggs/ docs/_build/
	find . -name '*.egg-info' -exec rm -fr {} +
	find . -name '*.egg' -exec rm -f {} +
	find . -name '*.DS_Store' -exec rm -f {} +

clean-pyc:
	find . -name '*.pyc' -exec rm -f {} +
	find . -name '*.pyo' -exec rm -f {} +
	find . -name '*~' -exec rm -f {} +
	find . -name '__pycache__' -exec rm -fr {} +
