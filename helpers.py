# helpers.py

import hashlib # this is used for generating file hashes to detect duplicates
import aiofiles
import re
from datetime import datetime




def validate_receipt_data(data: dict) -> dict:
    required_fields = ["merchant_name", "transaction_date", "total"]

    missing = []

    for field in required_fields:
        if not data.get(field):
            missing.append(field)

    if missing:
        return {
            "is_valid": False,
            "missing_fields": missing,
            "message": f"Receipt incomplete. Missing: {', '.join(missing)}. Please retake or upload a clearer receipt."
        }

    return {
        "is_valid": True,
        "missing_fields": [],
        "message": "Receipt looks good"
    }




async def calculate_file_hash(file_path: str) -> str:
    """
    Generate SHA256 hash of a file.
    Used to detect duplicate receipts.
    """
    sha256 = hashlib.sha256()

    async with aiofiles.open(file_path, "rb") as f:
        while True:
            chunk = await f.read(8192)
            if not chunk:
                break
            sha256.update(chunk)

    return sha256.hexdigest()




def normalize_category(category: str) -> str:
    if not category:
        return "Miscellaneous"
    
    category = category.lower().strip()

    mapping = {
        "office": "Office Supplies",
        "supplies": "Office Supplies",
        "travel": "Travel",
        "meal": "Meals & Entertainment",
        "meals": "Meals & Entertainment",
        "groceries": "Meals & Entertainment",
        "food": "Meals & Entertainment",
        "restaurant": "Meals & Entertainment",
        "utility": "Utilities",
        "rent": "Rent",
        "software": "Software & Subscriptions",
        "subscription": "Software & Subscriptions",
        "transport": "Transportation",
        "taxi": "Transportation",
        "uber": "Transportation",
        "health": "Healthcare",
    }

    for key in mapping: # this is used to map the category to the correct category
        if key in category:
            return mapping[key]

    return "Miscellaneous"

def get_deductible_percentage(category: str) -> float: # this will calculate the deductible percentage based on the category
    if "Meals" in category or "Entertainment" in category:
        return 0.50 
    business_categories = [
        "Office Supplies", "Travel", "Utilities", "Rent", 
        "Software & Subscriptions", "Transportation"
    ]
    if category in business_categories:
        return 1.0
    return 0.0

def normalize_date(date_str: str) -> str:
    """
    Attempts to normalize common date formats to YYYY-MM-DD.
    If it fails, returns today's date so it at least shows up in summaries.
    """
    if not date_str:
        return datetime.now().strftime("%Y-%m-%d")
        
    # Remove common noise
    date_str = date_str.strip().replace(",", " ").replace(".", "-").replace("/", "-")
    
    formats = [
        "%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y",
        "%Y %m %d", "%d %m %Y", "%m %d %Y",
        "%Y/%m/%d", "%b %d %Y", "%B %d %Y",
        "%d %b %Y", "%d %B %Y"
    ]
    
    for fmt in formats:
        try:
            dt = datetime.strptime(date_str, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
            
    # If standard formats fail, try to find 4 digits for year
    match = re.search(r"(\d{4})", date_str)
    if match:
        # Fallback to year-month-day if possible, else just return original
        return date_str
        
    return datetime.now().strftime("%Y-%m-%d")

def get_turbotax_category(category: str) -> str:
    mapping = {
        "Office Supplies": "Office Expenses",
        "Travel": "Travel",
        "Meals & Entertainment": "Meals and Entertainment",
        "Utilities": "Utilities",
        "Rent": "Rent on Business Property",
        "Software & Subscriptions": "Dues and Subscriptions",
        "Transportation": "Car and Truck Expenses",
        "Healthcare": "Medical Expenses",
        "Miscellaneous": "Other Business Expenses"
    }
    return mapping.get(category, "Other Business Expenses")