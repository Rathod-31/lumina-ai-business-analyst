"""Deterministic sample-data generator.

Seeds the database with:
  - 5 companies
  - 5 regions (North, South, East, West, Central)
  - 20 products across 4 categories
  - 50 customers
  - 1000 sales spread over 2 years, with an intentional **Q3 North dip**
    (North-region revenue in Jul-Sep is deliberately suppressed so analytics
    and eval tests have a known anomaly to detect).

Usage:
    python -m sample_data.generate                 # seed default (sqlite) DB
    python -m sample_data.generate --url sqlite:///./x.db
    python -m sample_data.generate --reset         # drop + recreate tables first
"""
from __future__ import annotations

import argparse
import random
from datetime import date, timedelta

from faker import Faker
from sqlalchemy import func, select

from database.models import (
    Base,
    Company,
    Customer,
    Product,
    Region,
    Sale,
)
from database.session import get_engine, get_sessionmaker, resolve_url

SEED = 42
REGIONS = [
    ("North", "USA"),
    ("South", "USA"),
    ("East", "USA"),
    ("West", "USA"),
    ("Central", "USA"),
]
CATEGORIES = ["Electronics", "Software", "Services", "Hardware"]
SEGMENTS = ["SMB", "Mid-Market", "Enterprise"]

# The dip: North revenue in Q3 (months 7-9) is multiplied by this factor.
Q3_NORTH_DIP_FACTOR = 0.35


def _quarter(m: int) -> int:
    return (m - 1) // 3 + 1


def generate(url: str | None = None, reset: bool = False) -> dict:
    fake = Faker()
    Faker.seed(SEED)
    random.seed(SEED)

    resolved = resolve_url(url)
    engine = get_engine(resolved)
    if reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    Session = get_sessionmaker(resolved)

    with Session() as s:
        # wipe existing rows for idempotent re-seed
        for model in (Sale, Customer, Product, Region, Company):
            s.query(model).delete()
        s.commit()

        companies = [
            Company(name=fake.unique.company(), industry=random.choice(CATEGORIES),
                    founded_year=random.randint(1990, 2015))
            for _ in range(5)
        ]
        regions = [Region(name=n, country=c) for n, c in REGIONS]
        products = [
            Product(name=f"{random.choice(CATEGORIES)} {fake.word().title()} {i+1}",
                    category=CATEGORIES[i % len(CATEGORIES)],
                    unit_price=round(random.uniform(20, 2000), 2))
            for i in range(20)
        ]
        s.add_all(companies + regions + products)
        s.flush()

        customers = [
            Customer(name=fake.unique.name(), segment=random.choice(SEGMENTS),
                     region_id=random.choice(regions).id)
            for _ in range(50)
        ]
        s.add_all(customers)
        s.flush()

        north_id = next(r.id for r in regions if r.name == "North")

        start = date.today() - timedelta(days=730)  # ~2 years back
        sales = []
        for _ in range(1000):
            d = start + timedelta(days=random.randint(0, 729))
            prod = random.choice(products)
            cust = random.choice(customers)
            qty = random.randint(1, 40)
            base_revenue = float(prod.unit_price) * qty

            # apply the intentional Q3 North dip
            if cust.region_id == north_id and _quarter(d.month) == 3:
                base_revenue *= Q3_NORTH_DIP_FACTOR

            sales.append(Sale(
                sale_date=d,
                company_id=random.choice(companies).id,
                region_id=cust.region_id,
                product_id=prod.id,
                customer_id=cust.id,
                quantity=qty,
                unit_price=prod.unit_price,
                revenue=round(base_revenue, 2),
            ))
        s.add_all(sales)
        s.commit()

        counts = {
            "companies": s.scalar(select(func.count()).select_from(Company)),
            "regions": s.scalar(select(func.count()).select_from(Region)),
            "products": s.scalar(select(func.count()).select_from(Product)),
            "customers": s.scalar(select(func.count()).select_from(Customer)),
            "sales": s.scalar(select(func.count()).select_from(Sale)),
        }
    return {"url": resolved, "counts": counts}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--url", default=None)
    p.add_argument("--reset", action="store_true")
    args = p.parse_args()
    result = generate(url=args.url, reset=args.reset)
    print("Seeded:", result["url"])
    for k, v in result["counts"].items():
        print(f"  {k:10s}: {v}")
