import argparse
import getpass
import os
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from sqlalchemy import URL, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError

TARGET_PRODUCT_COUNT = 500
SAMPLE_CATALOG = (
    (
        "Vitamins",
        (
            "Vitamin C",
            "Vitamin D3",
            "Daily Multivitamin",
            "Vitamin B12",
            "Calcium Supplement",
            "Zinc Supplement",
            "Omega-3 Supplement",
            "Magnesium Supplement",
            "Iron Supplement",
            "Electrolyte Powder",
        ),
        (
            "30 tablets",
            "60 tablets",
            "90 tablets",
            "120 tablets",
            "30 capsules",
            "60 capsules",
            "90 capsules",
            "120 capsules",
            "30 softgels",
            "60 softgels",
        ),
        "Wellness Labs",
    ),
    (
        "First aid",
        (
            "Adhesive Bandages",
            "Sterile Gauze Pads",
            "Medical Tape",
            "Antiseptic Wipes",
            "Elastic Bandage",
            "Instant Cold Pack",
            "Nitrile Gloves",
            "Wound Dressing",
            "Cotton Balls",
            "First Aid Kit",
        ),
        (
            "10 pack",
            "20 pack",
            "30 pack",
            "50 pack",
            "100 pack",
            "small pack",
            "medium pack",
            "large pack",
            "assorted pack",
            "travel kit",
        ),
        "CarePlus Supply",
    ),
    (
        "Devices",
        (
            "Digital Thermometer",
            "Blood Pressure Monitor",
            "Pulse Oximeter",
            "Nebulizer",
            "Heating Pad",
            "Digital Scale",
            "Glucose Meter",
            "Pill Organizer",
            "Cold Therapy Pack",
            "Stethoscope",
        ),
        (
            "standard",
            "compact",
            "portable",
            "large display",
            "travel model",
            "home model",
            "basic model",
            "plus model",
            "replacement unit",
            "accessory kit",
        ),
        "MedTech Supply",
    ),
    (
        "Personal care",
        (
            "Saline Nasal Spray",
            "Moisturizing Lotion",
            "Hand Sanitizer",
            "Gentle Cleanser",
            "Sunscreen Lotion",
            "Lip Balm",
            "Oral Rehydration Salts",
            "Heat Rub",
            "Cotton Swabs",
            "Cleansing Wipes",
        ),
        (
            "50 ml",
            "100 ml",
            "150 ml",
            "200 ml",
            "250 ml",
            "small pack",
            "medium pack",
            "large pack",
            "travel size",
            "family size",
        ),
        "Everyday Health",
    ),
    (
        "OTC medicine",
        (
            "Acetaminophen",
            "Ibuprofen",
            "Antacid Tablets",
            "Cough Drops",
            "Loratadine",
            "Cetirizine",
            "Throat Lozenges",
            "Allergy Tablets",
            "Oral Rehydration Salts",
            "Cold and Flu Tablets",
        ),
        (
            "10 count",
            "20 count",
            "30 count",
            "50 count",
            "60 count",
            "90 count",
            "100 count",
            "120 count",
            "small pack",
            "family pack",
        ),
        "Community Pharmacy Supply",
    ),
)


def required_identifier(value: str, setting: str) -> str:
    if not value or len(value.encode("utf-8")) > 63:
        raise ValueError(f"{setting} must be between 1 and 63 bytes")
    return value


def parse_database_url(value: str) -> URL:
    database_url = make_url(value)
    if database_url.host and "@" in database_url.host:
        scheme, separator, remainder = value.partition("://")
        if not separator:
            raise SystemExit("DATABASE_URL must include a scheme and '://'.")
        authority, slash, path = remainder.partition("/")
        userinfo, at, host_port = authority.rpartition("@")
        username, colon, password = userinfo.partition(":")
        if not at or not colon:
            raise SystemExit(
                "DATABASE_URL is invalid. Check its username, password, and host."
            )
        encoded_password = quote(password, safe="")
        value = (
            f"{scheme}://{username}:{encoded_password}@{host_port}"
            f"{slash}{path}"
        )
        database_url = make_url(value)
    return database_url


def initialize_inventory() -> None:
    backend_dir = str(Path(__file__).resolve().parent)
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)

    from app.main import initialize_database

    try:
        initialize_database()
    except ProgrammingError as error:
        if isinstance(error.orig, psycopg.errors.InsufficientPrivilege):
            raise SystemExit(
                "The database user lacks privileges on the inventory schema or "
                "tables. Use the database owner in DATABASE_URL or grant the "
                "application user the required schema, table, and sequence "
                "permissions."
            ) from error
        raise
    print("Created the inventory tables and added sample products if empty.")


def seed_sample_products() -> tuple[int, int]:
    backend_dir = str(Path(__file__).resolve().parent)
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)

    from app.db.session import SessionLocal
    from app.models.medicine import Medicine
    from app.models.stock_movement import StockMovement

    with SessionLocal() as db:
        current_count = db.query(Medicine).count()
        needed = max(0, TARGET_PRODUCT_COUNT - current_count)
        if not needed:
            return 0, current_count

        existing_skus = set(
            db.scalars(
                select(Medicine.sku).where(Medicine.sku.like("SAMPLE-%"))
            )
        )
        today = date.today()
        products = []
        index = 1
        while len(products) < needed:
            sku = f"SAMPLE-{index:04d}"
            index += 1
            if sku in existing_skus:
                continue
            existing_skus.add(sku)

            catalog_index = (int(sku.split("-")[1]) - 1) % TARGET_PRODUCT_COUNT
            category_index = catalog_index // 100
            product_index = (catalog_index % 100) // 10
            variant_index = catalog_index % 10
            category, names, variants, supplier = SAMPLE_CATALOG[category_index]
            quantity = (catalog_index * 29) % 201
            expiry_date = (
                None
                if category == "Devices"
                else today + timedelta(days=180 + (catalog_index * 17) % 900)
            )
            products.append(
                Medicine(
                    name=f"{names[product_index]} - {variants[variant_index]}",
                    category=category,
                    sku=sku,
                    quantity=quantity,
                    low_stock_threshold=10 + catalog_index % 6,
                    unit_price=Decimal("2.50")
                    + Decimal(catalog_index % 40) * Decimal("1.25"),
                    expiry_date=expiry_date,
                    supplier=supplier,
                    description="Sample inventory item for demonstration.",
                )
            )

        db.add_all(products)
        db.flush()
        db.add_all(
            [
                StockMovement(
                    medicine_id=product.id,
                    medicine_name=product.name,
                    sku=product.sku,
                    change_amount=product.quantity,
                    previous_quantity=0,
                    new_quantity=product.quantity,
                    reason="Initial stock",
                    note="Added by sample product seeder",
                )
                for product in products
            ]
        )
        db.commit()
        return len(products), db.query(Medicine).count()


def report_product_count() -> None:
    added, total = seed_sample_products()
    print(f"Inventory now contains {total} products; added {added} sample products.")


def main() -> None:
    load_dotenv(Path(__file__).with_name(".env"), override=False)

    configured_url = os.getenv("DATABASE_URL")
    if configured_url:
        database_url = parse_database_url(configured_url)
        if database_url.drivername == "postgresql":
            database_url = database_url.set(drivername="postgresql+psycopg")
        os.environ["DATABASE_URL"] = database_url.render_as_string(
            hide_password=False
        )
        initialize_inventory()
        report_product_count()
        return

    parser = argparse.ArgumentParser(
        description="Create the MediStore PostgreSQL role and database."
    )
    parser.add_argument(
        "--no-prompt",
        action="store_true",
        help="fail if the PostgreSQL admin password is not set in the environment",
    )
    args = parser.parse_args()

    admin_user = os.getenv("POSTGRES_ADMIN_USER", os.getenv("PGUSER", "postgres"))
    admin_password = os.getenv("POSTGRES_ADMIN_PASSWORD", os.getenv("PGPASSWORD"))
    if admin_password is None:
        if args.no_prompt or not sys.stdin.isatty():
            raise SystemExit(
                "Set POSTGRES_ADMIN_PASSWORD to the PostgreSQL administrator "
                "password before running this script non-interactively."
            )
        admin_password = getpass.getpass(
            f"Password for PostgreSQL admin user {admin_user}: "
        )

    host = os.getenv("PGHOST", "localhost")
    port = int(os.getenv("PGPORT", "5432"))
    database_name = required_identifier(
        os.getenv("MEDICAL_STORE_DB_NAME", "medical_store"),
        "MEDICAL_STORE_DB_NAME",
    )
    database_user = required_identifier(
        os.getenv("MEDICAL_STORE_DB_USER", "storeuser"),
        "MEDICAL_STORE_DB_USER",
    )
    database_password = os.getenv("MEDICAL_STORE_DB_PASSWORD", "storeuser")

    try:
        with psycopg.connect(
            host=host,
            port=port,
            dbname=os.getenv("POSTGRES_ADMIN_DATABASE", "postgres"),
            user=admin_user,
            password=admin_password,
            connect_timeout=5,
            autocommit=True,
        ) as admin:
            with admin.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM pg_roles WHERE rolname = %s",
                    (database_user,),
                )
                if cursor.fetchone():
                    cursor.execute(
                        sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                            sql.Identifier(database_user),
                            sql.Literal(database_password),
                        )
                    )
                    print(f"Updated password for role '{database_user}'.")
                else:
                    cursor.execute(
                        sql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD {}").format(
                            sql.Identifier(database_user),
                            sql.Literal(database_password),
                        )
                    )
                    print(f"Created role '{database_user}'.")

                cursor.execute(
                    "SELECT 1 FROM pg_database WHERE datname = %s",
                    (database_name,),
                )
                if cursor.fetchone():
                    cursor.execute(
                        sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                            sql.Identifier(database_name),
                            sql.Identifier(database_user),
                        )
                    )
                    print(
                        f"Database '{database_name}' already exists; "
                        f"assigned it to '{database_user}'."
                    )
                else:
                    cursor.execute(
                        sql.SQL("CREATE DATABASE {} OWNER {}").format(
                            sql.Identifier(database_name),
                            sql.Identifier(database_user),
                        )
                    )
                    print(f"Created database '{database_name}'.")

        database_url = URL.create(
            "postgresql+psycopg",
            username=database_user,
            password=database_password,
            host=host,
            port=port,
            database=database_name,
        )
        os.environ["DATABASE_URL"] = database_url.render_as_string(
            hide_password=False
        )

        initialize_inventory()
        report_product_count()
    except psycopg.OperationalError as error:
        raise SystemExit(
            f"Could not connect to PostgreSQL at {host}:{port} as {admin_user}. "
            "Check that PostgreSQL is running and the admin credentials are correct. "
            f"Details: {error}"
        ) from error


if __name__ == "__main__":
    main()
