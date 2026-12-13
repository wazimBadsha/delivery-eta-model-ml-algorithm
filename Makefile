.PHONY: test profile-example run-demo

test:
	PYTHONPATH=src python -m unittest discover -s tests -v

profile-example:
	PYTHONPATH=src python -m delivery_eta profile tests/fixtures_synthetic_orders.csv --timestamp-column order_created_at --target-column delivery_time_min

run-demo:
	python -m pip install -e ".[app]"
	uvicorn delivery_eta.api:app --host 127.0.0.1 --port 8000
