from sqlalchemy import Column, Integer, String, Float, DateTime, Text, ForeignKey
from sqlalchemy.orm import relationship
from datetime import datetime
from database.base import Base


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, unique=True, nullable=False)


class Receipt(Base):
    __tablename__ = "receipts"

    id = Column(Integer, primary_key=True, index=True)

    filename = Column(String)
    merchant_name = Column(String)
    transaction_date = Column(String)

    subtotal = Column(Float)
    tax = Column(Float)
    total = Column(Float)

    currency = Column(String)

    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    category = Column(String, nullable=True) # Direct string column for easy viewing in DB tools
    category_rel = relationship("Category") # Renamed relationship to avoid name conflict

    notes = Column(Text, nullable=True)

    file_path = Column(String)
    file_hash = Column(String, index=True) # Fingerprint of the file content
    created_at = Column(DateTime, default=datetime.utcnow)