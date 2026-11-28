PY := .venv/bin/python

.PHONY: setup run reset test migrations lint

setup:            ## one-time: venv, deps, database, demo data
	python3 -m venv .venv
	.venv/bin/pip install -q -r requirements.txt
	$(PY) manage.py migrate
	$(PY) manage.py seed_demo

run:              ## the one command: migrate and serve on the local network
	$(PY) manage.py migrate -v0
	$(PY) manage.py runserver 0.0.0.0:8000

reset:            ## wipe and reload synthetic demo data
	$(PY) manage.py reset_demo

test:
	$(PY) manage.py test

migrations:       ## Nelson only
	$(PY) manage.py makemigrations core identity clinical frontdesk outreach pharmacy staffing

lint:             ## format + lint before you push
	.venv/bin/ruff format .
	.venv/bin/ruff check . --fix
