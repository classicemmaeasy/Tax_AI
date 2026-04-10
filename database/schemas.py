from pydantic import BaseModel
from typing import List, Optional


class ReceiptData(BaseModel):  # this are field to be extracted from the receipt
    merchant_name: Optional[str]
    transaction_date: Optional[str]
    subtotal: Optional[float]
    tax: Optional[float]
    total: Optional[float]
    currency: Optional[str]
    category: Optional[str]
    notes: Optional[str] = None # for search + manual input later
    is_receipt: Optional[bool]

