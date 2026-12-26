Hi, I have completed the Member 1 data ingestion and staging setup.

The following inputs are available for your incident detection and reliability checks:

- `pipeline_runs.csv`
- `pipeline_tasks.csv`
- `pipeline_logs.csv`
- `orders_batch.csv`
- `payments_batch.csv`
- `inventory_snapshot.csv`
- `data_quality_results.csv`
- `pipeline_config.json`
- `schema_contract.json`

The project includes 500 synthetic orders, 350 payments and 50 inventory records. The ingestion module reads the source datasets, and the staging module writes copies into a separate staging folder without modifying raw data.

You can use these files to implement partial-load detection, duplicate detection, payment reconciliation, schema-drift detection, late-arriving data checks and data-quality threshold validation. Please let me know if you need additional incident-specific sample records.