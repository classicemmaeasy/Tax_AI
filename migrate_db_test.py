r"""
Run this once to ensure all DB tables and columns exist.
Usage:  .venv\Scripts\python.exe migrate_db.py
"""
import asyncio
from sqlalchemy import text
from database.database import engine
from database.base import Base

# Import models so Base knows about them
from database.model import Receipt  # noqa


async def migrate():
    async with engine.begin() as conn:
        # Create tables if they don't exist (safe - won't drop existing)
        await conn.run_sync(Base.metadata.create_all)

        # Ensure every column exists (ALTER TABLE ADD COLUMN IF NOT EXISTS)
        columns = {
            "receipts": [
                ("filename",         "VARCHAR"),
                ("merchant_name",    "VARCHAR"),
                ("transaction_date", "VARCHAR"),
                ("subtotal",         "FLOAT"),
                ("tax",              "FLOAT"),
                ("total",            "FLOAT"),
                ("currency",         "VARCHAR"),
                ("category",         "VARCHAR"),
                ("notes",            "TEXT"),
                ("file_path",        "VARCHAR"),
                ("file_hash",        "VARCHAR"),
                ("created_at",       "TIMESTAMP"),
            ]
        }

        for table, cols in columns.items():
            for col, col_type in cols:
                try:
                    await conn.execute(
                        text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {col} {col_type}")
                    )
                    print(f"  ✓ {table}.{col}")
                except Exception as e:
                    print(f"  ⚠ {table}.{col}: {e}")

        print("\nMigration complete.")


asyncio.run(migrate())
