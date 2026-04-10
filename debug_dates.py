import asyncio
from database.database import AsyncSessionLocal
from database.model import Receipt
from sqlalchemy import select

async def check():
    async with AsyncSessionLocal() as s:
        res = await s.execute(select(Receipt.id, Receipt.transaction_date, Receipt.total, Receipt.merchant_name))
        rows = res.all()
        print(f"Total records: {len(rows)}")
        for r in rows:
            print(f"  ID={r.id} | date='{r.transaction_date}' | total={r.total} | merchant={r.merchant_name}")

asyncio.run(check())
