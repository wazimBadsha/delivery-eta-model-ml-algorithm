.PHONY: test profile-example

test:
	PYTHONPATH=src python -m unittest discover -s tests -v

profile-example:
	PYTHONPATH=src python -m delivery_eta profile tests/fixtures_synthetic_orders.csv --timestamp-column order_created_at --target-column delivery_time_min
