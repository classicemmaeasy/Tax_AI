import os
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker

# 1. Get the URL from Render, or fallback to local
raw_url = os.getenv("DATABASE_URL", "postgresql+asyncpg://postgres:1234@localhost/receipt_db")

# 2. Render provides strings starting with postgres:// or postgresql://
# We must ensure it uses the asyncpg driver
if raw_url.startswith("postgres://"):
    raw_url = raw_url.replace("postgres://", "postgresql+asyncpg://", 1)
elif raw_url.startswith("postgresql://"):
    raw_url = raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)

DATABASE_URL = raw_url

engine = create_async_engine(
    DATABASE_URL,
    echo=False,  # Turned off so it doesn't spam Render logs
)

AsyncSessionLocal = sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False
)