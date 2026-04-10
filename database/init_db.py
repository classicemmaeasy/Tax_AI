import asyncio
from database.database import engine
from database.base import Base
from database.model import Receipt

async def init():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

asyncio.run(init())