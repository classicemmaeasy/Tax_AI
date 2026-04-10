# import asyncio
# from database.database import AsyncSessionLocal
# from database.model import Receipt
# from sqlalchemy import select

# async def check():
#     async with AsyncSessionLocal() as s:
#         res = await s.execute(select(Receipt))
#         rows = res.scalars().all()
#         print(f'Total records in DB: {len(rows)}')
#         for r in rows:
#             print(f'ID={r.id}, Date={r.transaction_date}, Merchant={r.merchant_name}, Total={r.total}')

# if __name__ == "__main__":
#     asyncio.run(check())
