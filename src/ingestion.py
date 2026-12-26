import os
import json
import pandas as pd

def ingest_data():
    with open("config/pipeline_config.json") as file:
        config = json.load(file)

    datasets = {}

    for name, path in config["source_paths"].items():
        if not os.path.exists(path):
            raise FileNotFoundError(f"Missing file: {path}")

        df = pd.read_csv(path)
        datasets[name] = df

        print(f"{name}: {len(df)} records ingested")

    return datasets

if __name__ == "__main__":
    ingest_data()