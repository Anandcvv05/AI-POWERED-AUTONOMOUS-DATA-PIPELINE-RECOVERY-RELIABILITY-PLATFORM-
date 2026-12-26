import os
from ingestion import ingest_data

def stage_data():
    os.makedirs("data/staging", exist_ok=True)

    datasets = ingest_data()

    for name, df in datasets.items():
        output_path = f"data/staging/{name}_staging.csv"

        df.to_csv(output_path, index=False)

        print(f"{name}: staged {len(df)} records")

if __name__ == "__main__":
    stage_data()