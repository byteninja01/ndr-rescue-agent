.PHONY: install migrate sync run test lint clean

install:
	python -m pip install -r requirements.txt

migrate:
	alembic upgrade head

sync:
	python -m app.tms.sync_cli

run:
	uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

test:
	pytest -q

lint:
	ruff check app tests

format:
	ruff format app tests

clean:
	rm -rf .pytest_cache .ruff_cache __pycache__
