PYTHON ?= python3
VENV   := .venv/bin

.PHONY: kur web calistir test docker

kur:            ## Python ortamı ve arayüz bağımlılıkları
	$(PYTHON) -m venv .venv
	$(VENV)/pip install -r api/requirements.txt
	cd web && npm ci

web:            ## Arayüzü derler (web/dist)
	cd web && npm run build

calistir: web   ## http://localhost:8000
	set -a; [ ! -f .env ] || . ./.env; set +a; \
	cd api && ../$(VENV)/uvicorn app.main:app --port 8000

test:           ## API ve arayüz testleri, tip denetimi
	cd api && ../$(VENV)/python -m pytest -q
	cd web && npm run typecheck && npm test -- --passWithNoTests

docker:         ## Sunucudaki kurulumun aynısı
	docker compose up --build
