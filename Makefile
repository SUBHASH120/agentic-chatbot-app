run-api:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

run-ui:
	streamlit run ui/app.py --server.port 8501

test:
	pytest -q

pre-push:
	powershell -ExecutionPolicy Bypass -File scripts/pre-push.ps1

compose-up:
	docker compose up --build
