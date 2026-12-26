import os
import random
import pandas as pd
from faker import Faker

fake = Faker()
Faker.seed(42)
random.seed(42)

os.makedirs("data/raw", exist_ok=True)

# Generate 500 orders
orders = []

for i in range(1, 501):
    orders.append({
        "order_id": f"ORD{i:04d}",
        "customer_id": f"CUST{random.randint(1, 150):04d}",
        "product_id": f"PROD{random.randint(1, 50):03d}",
        "order_date": fake.date_between(
            start_date="-30d", end_date="today"
        ),
        "quantity": random.randint(1, 10),
        "unit_price": random.randint(100, 5000),
        "discount": random.randint(0, 20),
        "source_system": random.choice(
            ["Website", "Mobile App", "Store"]
        )
    })

orders_df = pd.DataFrame(orders)
orders_df.to_csv("data/raw/orders_batch.csv", index=False)

# Generate 350 payments
payments = []

for i in range(1, 351):
    order = orders[i - 1]

    payments.append({
        "payment_id": f"PAY{i:04d}",
        "order_id": order["order_id"],
        "amount": round(
            order["quantity"] * order["unit_price"]
            * (1 - order["discount"] / 100), 2
        ),
        "payment_status": random.choice(
            ["SUCCESS", "FAILED", "PENDING"]
        ),
        "payment_time": fake.date_time_this_month()
    })

payments_df = pd.DataFrame(payments)
payments_df.to_csv("data/raw/payments_batch.csv", index=False)

# Generate inventory
inventory = []

for i in range(1, 51):
    inventory.append({
        "product_id": f"PROD{i:03d}",
        "snapshot_date": fake.date_this_month(),
        "available_quantity": random.randint(0, 500),
        "warehouse_id": f"WH{random.randint(1, 5):02d}"
    })

pd.DataFrame(inventory).to_csv(
    "data/raw/inventory_snapshot.csv", index=False
)

print("Orders generated:", len(orders_df))
print("Payments generated:", len(payments_df))
print("Inventory generated:", len(inventory))