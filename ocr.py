import asyncio
import json
import os
import base64
import re
import math
from datetime import datetime, timedelta


from fastapi import FastAPI, UploadFile, File, Request
from fastapi.responses import JSONResponse, Response, FileResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from typing import List, Annotated
import csv
import io

import aiofiles
from dotenv import load_dotenv
from openai import AsyncOpenAI
from groq import AsyncGroq
from database.schemas import ReceiptData

from helpers import calculate_file_hash, validate_receipt_data, normalize_category, get_deductible_percentage, get_turbotax_category, normalize_date
import pandas as pd
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet

from fastapi import Query
from sqlalchemy import select, and_, func, text
from sqlalchemy.orm import selectinload
from fastapi import HTTPException

from database.database import AsyncSessionLocal, engine
from database.model import Receipt, Category
from database.base import Base
from contextlib import asynccontextmanager


async def get_or_create_category(name: str, session) -> int: # this is used to get or create a category                             
    result = await session.execute(select(Category).where(Category.name == name))
    category = result.scalar_one_or_none()
    if not category:
        category = Category(name=name)
        session.add(category)
        await session.flush()
    return category.id
 

# ==========================================
# OPENAI SETUP (Commented Out per request)
# ==========================================
# load_dotenv()
# OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
# client = AsyncOpenAI(api_key=OPENAI_API_KEY)
# semaphore = asyncio.Semaphore(5)

# ==========================================
# GEMINI SETUP (Commented Out)
# ==========================================
# import google.generativeai as genai
# import PIL.Image
# 
# load_dotenv()
# GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
# if GEMINI_API_KEY:
#     print(f"DEBUG: Gemini API Key found (starts with {GEMINI_API_KEY[:4]}...)")
#     genai.configure(api_key=GEMINI_API_KEY)
# else:
#     print("DEBUG: Gemini API Key NOT FOUND in environment!")
# 
# # Using gemini-2.0-flash (Verified in list_models.py)
# gemini_model = genai.GenerativeModel('gemini-2.0-flash')

# ==========================================
# GROQ SETUP (Llama 3.2 Vision)
# ==========================================
load_dotenv()
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
groq_client = AsyncGroq(api_key=GROQ_API_KEY)

# Limit concurrent requests
semaphore = asyncio.Semaphore(5)


TEMP_DIR = "temp"
if not os.path.exists(TEMP_DIR):
    os.makedirs(TEMP_DIR)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Auto-initialize database tables when the app starts
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield

app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


# -----------------------------
# Save uploaded file async
# -----------------------------
async def save_upload_file(upload_file: UploadFile, destination: str):
    """
    Save uploaded file asynchronously.
    """
    async with aiofiles.open(destination, "wb") as out_file:  # the async here is for async file operations which means it will not block the event loop
        content = await upload_file.read()
        await out_file.write(content)


# -----------------------------
# OCR function using OpenAI (Commented Out)
# -----------------------------
# async def gpt4o_ocr(file_path: str) -> dict:
#     try:
#         async with aiofiles.open(file_path, "rb") as f:
#             file_bytes = await f.read()
#             base64_image = base64.b64encode(file_bytes).decode("utf-8")  
# 
#         async with semaphore:
#             response = await client.beta.chat.completions.parse(
#                 model="gpt-4o-mini",
#                 messages=[
#                     {
#                         "role": "system",
#                         "content": "You are a receipt extraction system. You must extract data according to the schema. If the input is not a receipt, set is_receipt to false."
#                     },
#                     {
#                         "role": "user",
#                         "content": [
#                             {
#                                 "type": "text",
#                                 "text": """
# Extract structured data from this receipt.
# 
# Rules:
# - If a field is missing, return null.
# - Date MUST be in YYYY-MM-DD format.
# - Currency MUST be one of: NGN, USD, GBP, EUR.
# - Based on the items on the receipt, suggest a CRA/IRS-aligned tax category.
# ...
# """
#                             },
#                             {
#                                 "type": "image_url",
#                                 "image_url": {
#                                     "url": f"data:image/jpeg;base64,{base64_image}"
#                                 }
#                             }
#                         ],
#                     }
#                 ],
#                 response_format=ReceiptData,
#             )
# 
#         extracted = response.choices[0].message.parsed
#         
#         if not extracted or not extracted.is_receipt:
#             return {"error": "Not a receipt", "message": "This is not a valid receipt."}
# 
#         extracted_dict = extracted.model_dump()
#         extracted_dict["category"] = normalize_category(extracted_dict.get("category"))
#         return extracted_dict
# 
#     except Exception as e:
#         return {"error": str(e)}

# -----------------------------
# OCR function using Gemini (Commented Out)
# -----------------------------
# async def gemini_ocr(file_path: str) -> dict:
#     img = None
#     try:
#         # Load image via Pillow for generativeai
#         img = PIL.Image.open(file_path)
# 
#         prompt = """ ... """
# 
#         async with semaphore:
#             # Generate content using Gemini
#             response = await gemini_model.generate_content_async(
#                 [prompt, img],
#                 generation_config=genai.GenerationConfig(
#                     response_mime_type="application/json"
#                 )
#             )
# 
#         # Close image immediately after Gemini is done
#         if img:
#             img.close()
# 
#         extracted_dict = json.loads(response.text)
#         ...
#         return extracted_dict
# 
#     except Exception as e:
#         return {"error": str(e)}
#     finally:
#         if img:
#             img.close()

# -----------------------------
# OCR function using Groq Llama 3.2 Vision
# -----------------------------
async def groq_ocr(file_path: str) -> dict:
    try:
        async with aiofiles.open(file_path, "rb") as f:
            file_bytes = await f.read()
            base64_image = base64.b64encode(file_bytes).decode("utf-8")

        prompt = """
        Extract structured data from this receipt.
        
        Rules:
        - If a field is missing, return null.
        - Date MUST be in YYYY-MM-DD format.
        - Currency MUST be one of: NGN, USD, GBP, EUR.
        - Based on the items on the receipt, suggest a CRA/IRS-aligned tax category.
        
        Categorization Rules:
        Choose ONLY ONE category that best represents the items on the receipt from this list:
        - Office Supplies
        - Travel
        - Meals & Entertainment
        - Utilities
        - Rent
        - Food
        - Software & Subscriptions
        - Transportation
        - Healthcare
        - Groceries
        - Miscellaneous
        
        - If unsure → return "Miscellaneous"
        - If the image is NOT a receipt, set "is_receipt": false.
        
        Output MUST be MUST BE ONLY RAW JSON matching this schema:
        {
          "is_receipt": bool,
          "filename": string | null,
          "merchant_name": string | null,
          "transaction_date": string | null,
          "subtotal": float | null,
          "tax": float | null,
          "total": float | null,
          "currency": string | null,
          "category": string | null,
          "notes": string | null
        }
        """

        async with semaphore:
            response = await groq_client.chat.completions.create(
                model="meta-llama/llama-4-scout-17b-16e-instruct",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:image/jpeg;base64,{base64_image}"
                                }
                            }
                        ]
                    }
                ],
                response_format={"type": "json_object"},
                temperature=0.0
            )

        extracted_dict = json.loads(response.choices[0].message.content)

        if not extracted_dict.get("is_receipt", True):
            return {"error": "Not a receipt", "message": "This is not a valid receipt."}

        # Normalize category
        extracted_dict["category"] = normalize_category(extracted_dict.get("category"))

        return extracted_dict

    except Exception as e:
        return {"error": str(e)}




# -----------------------------
# Homepage
# -----------------------------
@app.get("/")
async def home(request: Request):
    return templates.TemplateResponse(
        request=request, name="index.html", context={}
    )


# -----------------------------
# OCR Endpoint
# -----------------------------
@app.post("/extract_text")
async def extract_text(files: List[UploadFile] = File(...)):

    save_tasks = []
    ocr_tasks = []
    temp_files = []

    seen_filenames = set()
    seen_hashes = set()

    # -------------------------
    # Save files in parallel
    # -------------------------
    for file in files:
        temp_path = os.path.join(TEMP_DIR, file.filename)
        temp_files.append(temp_path)

        save_tasks.append(
            asyncio.create_task(
                save_upload_file(file, temp_path)
            )
        )

    await asyncio.gather(*save_tasks) # this is used to save the files in parallel which means it will not block the event loop

    # -------------------------
    # Detect duplicates + OCR
    # -------------------------
    for i, temp_path in enumerate(temp_files):

        duplicate_reason = None

        # Check duplicate filename
        if files[i].filename in seen_filenames:
            duplicate_reason = "Duplicate filename"

        # Hash file to detect duplicate content
        file_hash = await calculate_file_hash(temp_path)

        if file_hash in seen_hashes:
            duplicate_reason = "Duplicate receipt content"

        seen_filenames.add(files[i].filename)
        seen_hashes.add(file_hash)

        # If duplicate → flag it
        if duplicate_reason:
            ocr_tasks.append(
                asyncio.create_task(
                    asyncio.sleep(
                        0,
                        result=f"FLAGGED: {duplicate_reason}"
                    )
                )
            )
        else:
            # Run OCR (limited by semaphore inside OCR function)
            ocr_tasks.append(
                asyncio.create_task(
                    groq_ocr(temp_path)
                )
            )

    # Run OCR tasks concurrently
    results_texts = await asyncio.gather(*ocr_tasks)

    # -------------------------
    # Build response
    # -------------------------
    final_results = []

    for i, file in enumerate(files):
        result = results_texts[i]

        # Handle flagged duplicates separately
        if isinstance(result, str) and result.startswith("FLAGGED"):
            final_results.append({
                "filename": file.filename,
                "status": "flagged",
                "message": result
            })
        elif isinstance(result, dict) and "error" in result:
            # Catch OpenAI fatal errors (like 'Not a receipt') early
            final_results.append({
                "filename": file.filename,
                "status": "invalid",
                "message": result.get("message", result.get("error"))
            })
        else:
            # Run validation here
            validation = validate_receipt_data(result)

            final_results.append({
                "filename": file.filename,
                "status": "valid" if validation["is_valid"] else "invalid",
                "data": result,
                "validation": validation
            })

        # Cleanup
        if os.path.exists(temp_files[i]):
            os.remove(temp_files[i])
    return JSONResponse({"results": final_results})


# -----------------------------
# Upload + Persist to DB
# -----------------------------
@app.post("/receipts/upload")
async def upload_receipt(files: List[UploadFile] = File(...)):
    """Upload receipts, run OCR, and save valid results to the database."""

    save_tasks = []
    ocr_tasks = []
    temp_files = []
    
    # Store hashes to pass to save logic
    calculated_hashes = []

    # 1. Save temp files in parallel
    for file in files:
        temp_path = os.path.join(TEMP_DIR, file.filename)
        temp_files.append(temp_path)
        save_tasks.append(asyncio.create_task(save_upload_file(file, temp_path)))

    await asyncio.gather(*save_tasks)

    # 2. GLOBAL Duplicate detection + queue OCR tasks
    async with AsyncSessionLocal() as session:
        for i, temp_path in enumerate(temp_files):
            file_hash = await calculate_file_hash(temp_path)
            calculated_hashes.append(file_hash)
            
            # Check DB for duplicate hash or filename
            db_duplicate = await session.execute(
                select(Receipt).where(
                    (Receipt.file_hash == file_hash) | (Receipt.filename == files[i].filename)
                )
            )
            existing = db_duplicate.scalars().first()

            if existing:
                reason = "Receipt already exists (content)" if existing.file_hash == file_hash else "Receipt already exists (filename)"
                ocr_tasks.append(asyncio.create_task(asyncio.sleep(0, result=f"FLAGGED: {reason}")))
            else:
                ocr_tasks.append(asyncio.create_task(groq_ocr(temp_path)))

    # 3. Run OCR concurrently
    results_texts = await asyncio.gather(*ocr_tasks)

    # 4. Persist valid results to DB
    final_results = []
    async with AsyncSessionLocal() as session:
        for i, file in enumerate(files):
            result = results_texts[i]

            if isinstance(result, str) and result.startswith("FLAGGED"):
                final_results.append({"filename": file.filename, "status": "flagged", "message": result})
                continue
            
            if isinstance(result, dict) and "error" in result:
                final_results.append({"filename": file.filename, "status": "invalid", "message": result.get("message", result.get("error"))})
                continue

            validation = validate_receipt_data(result)
            is_valid = validation["is_valid"]

            # ENSURE we have a merchant or at least some basic data before saving
            # ENSURE we have a merchant or at least some basic data before saving
            if is_valid and result.get("merchant_name"):
                cat_name = result.get("category", "Miscellaneous")
                category_id = await get_or_create_category(cat_name, session)

                if not os.path.exists("storage"):
                    os.makedirs("storage")
                storage_path = os.path.join("storage", file.filename)

                # Move file from temp to storage
                try:
                    if os.path.exists(temp_files[i]):
                        with open(temp_files[i], "rb") as f_in:
                            with open(storage_path, "wb") as f_out:
                                f_out.write(f_in.read())
                except Exception as e:
                    print(f"DEBUG: Error copying file: {e}")

                print(f"DEBUG: Saving Receipt {file.filename} - Merchant: {result.get('merchant_name')}, Total: {result.get('total')}")
                
                # Normalize the extraction date to YYYY-MM-DD
                norm_date = normalize_date(result.get("transaction_date"))

                # Find smallest unused ID (reuse gaps from deletions)
                gap_result = await session.execute(text("""
                    SELECT COALESCE(
                        (SELECT s FROM generate_series(1, COALESCE((SELECT MAX(id) FROM receipts), 0) + 1) AS s
                         WHERE s NOT IN (SELECT id FROM receipts)
                         ORDER BY s LIMIT 1),
                        1
                    )
                """))
                next_id = gap_result.scalar()

                session.add(Receipt(
                    id=next_id,
                    filename=file.filename,
                    merchant_name=result.get("merchant_name"),
                    transaction_date=norm_date,
                    subtotal=result.get("subtotal"),
                    tax=result.get("tax"),
                    total=result.get("total"),
                    currency=result.get("currency"),
                    category_id=category_id,
                    category=cat_name, 
                    notes=result.get("notes"),
                    file_path=storage_path,
                    file_hash=calculated_hashes[i] 
                ))
            else:
                print(f"DEBUG: Skipping save for {file.filename} - Invalid or missing merchant: {result.get('merchant_name')}")

            final_results.append({
                "filename": file.filename,
                "status": "valid" if is_valid else "invalid",
                "data": result,
                "validation": validation
            })

        await session.commit()

    # 5. Cleanup temp files
    for tp in temp_files:
        if os.path.exists(tp):
            os.remove(tp)

    return {"message": "Processing complete", "results": final_results}


@app.get("/receipts/search") # this is for searching receipts in the database
async def search_receipts(
    keyword: str = Query(None),
    merchant: str = Query(None),
    category: str = Query(None),
    currency: str = Query(None),

    min_amount: float = Query(None),
    max_amount: float = Query(None),

    start_date: str = Query(None),
    end_date: str = Query(None),

    page: int = 1,
    limit: int = 10,
    export_csv: bool = False
):
    async with AsyncSessionLocal() as session: 

        query = select(Receipt) # simplified
        filters = []

        # Keyword search (merchant + notes)
        if keyword:
            filters.append(
                (Receipt.merchant_name.ilike(f"%{keyword}%")) |
                (Receipt.notes.ilike(f"%{keyword}%"))
            )

        # Exact filters
        if merchant:
            filters.append(Receipt.merchant_name.ilike(f"%{merchant}%"))

        if category:
            filters.append(Receipt.category.ilike(f"%{category}%"))

        if currency:
            filters.append(Receipt.currency == currency)

        # Amount filters
        if min_amount is not None:
            filters.append(Receipt.total >= min_amount)

        if max_amount is not None:
            filters.append(Receipt.total <= max_amount)

        # Date filters (string-based for now)
        if start_date:
            filters.append(Receipt.transaction_date >= start_date)

        if end_date:
            filters.append(Receipt.transaction_date <= end_date)

        # Apply filters
        if filters:
            query = query.where(and_(*filters)) #* is used to unpack the filters

        # -------------------------
        # COUNT TOTAL (ADD HERE)
        # -------------------------
        count_query = select(func.count()).select_from(Receipt) # this is used to count the total number of receipts

        if filters:
            count_query = count_query.where(and_(*filters)) #* is used to unpack the filters

        total_result = await session.execute(count_query) # this is used to execute the count query
        total = total_result.scalar()


        if export_csv:
            # Skip offset/limit, download everything that matches
            result = await session.execute(query)
            receipts = result.scalars().all()
            
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(["ID", "Merchant_Name", "Transaction_Date", "Total", "Currency", "Category", "Notes", "File_Path"])
            for r in receipts:
                writer.writerow([r.id, r.merchant_name, r.transaction_date, r.total, r.currency, r.category, r.notes, r.file_path])
                
            return Response(
                content=output.getvalue(),
                media_type="text/csv",
                headers={"Content-Disposition": "attachment; filename=receipts_export.csv"}
            )

        # Pagination is used to limit the number of results returned at a time
        offset = (page - 1) * limit
        query = query.order_by(Receipt.id.desc()).offset(offset).limit(limit)

        result = await session.execute(query)
        receipts = result.scalars().all()

        return {
        "page": page,
        "limit": limit,
        "total": total,
        "pages": math.ceil(total / limit) if total else 0,
        "results": [
        {
            "id": r.id,
            "merchant_name": r.merchant_name,
            "transaction_date": r.transaction_date,
            "total": r.total,
            "currency": r.currency,
            "category": r.category, # simpler
            "notes": r.notes,
        }
        for r in receipts
    ]
}



@app.get("/receipts/table")
async def get_receipts_table(page: int = 1, limit: int = 10):
    async with AsyncSessionLocal() as session:

        offset = (page - 1) * limit

        result = await session.execute(
            select(Receipt)
            .order_by(Receipt.id.desc())
            .offset(offset)
            .limit(limit)
        )

        receipts = result.scalars().all()

        total_res = await session.execute(select(func.count()).select_from(Receipt))
        total = total_res.scalar()

        return {
            "total": total,
            "results": [
                {
                    "id": r.id,
                    "merchant_name": r.merchant_name,
                    "transaction_date": r.transaction_date,
                    "total": r.total,
                    "currency": r.currency,
                    "category": r.category, # simpler
                    "notes": r.notes
                }
                for r in receipts
            ]
        }


@app.put("/receipts/{receipt_id}")
async def update_receipt(
    receipt_id: int,
    merchant_name: str = None,
    transaction_date: str = None,
    total: float = None,
    currency: str = None,
    category_name: str = None,
    notes: str = None
):
    async with AsyncSessionLocal() as session:

        receipt = await session.get(Receipt, receipt_id)

        if not receipt:
            raise HTTPException(404, "Receipt not found")

        # Update fields if provided
        if merchant_name:
            receipt.merchant_name = merchant_name

        if transaction_date:
            receipt.transaction_date = transaction_date

        if total is not None:
            receipt.total = total

        if currency:
            receipt.currency = currency

        if notes is not None:
            receipt.notes = notes

        # Handle category update
        if category_name:
            category_id = await get_or_create_category(category_name, session)
            receipt.category_id = category_id

        await session.commit()

        return {"message": "Receipt updated successfully"}



@app.put("/receipts/{receipt_id}/notes")
async def update_notes(receipt_id: int, notes: str):
    async with AsyncSessionLocal() as session:

        receipt = await session.get(Receipt, receipt_id)

        if not receipt:
            raise HTTPException(404, "Receipt not found")

        receipt.notes = notes
        await session.commit()

        return {"message": "Notes updated"}


@app.delete("/receipts/{receipt_id}")
async def delete_receipt(receipt_id: int):
    async with AsyncSessionLocal() as session:
        receipt = await session.get(Receipt, receipt_id)
        if not receipt:
            raise HTTPException(404, "Receipt not found")

        # Delete file from storage
        if receipt.file_path and os.path.exists(receipt.file_path):
            os.remove(receipt.file_path)

        await session.delete(receipt)
        await session.commit()

        # Reset sequence to current MAX(id) so next auto-increment is MAX+1
        await session.execute(text(
            "SELECT setval('receipts_id_seq', COALESCE((SELECT MAX(id) FROM receipts), 0))"
        ))
        await session.commit()
        return {"message": "Receipt deleted"}


@app.get("/receipts/{receipt_id}/file")
async def get_receipt_file(receipt_id: int):
    async with AsyncSessionLocal() as session:
        receipt = await session.get(Receipt, receipt_id)
        if not receipt:
            raise HTTPException(404, "Receipt not found")

        if not os.path.exists(receipt.file_path):
            raise HTTPException(404, "File not found")

        return FileResponse(
            receipt.file_path,
            filename=receipt.filename
        )


@app.get("/receipts/summary")
async def get_receipt_summary():
    async with AsyncSessionLocal() as session:
        now = datetime.now()

        # Define period boundaries
        start_of_week    = datetime(now.year, now.month, now.day) - timedelta(days=now.weekday())
        start_of_month   = datetime(now.year, now.month, 1)
        quarter_month    = ((now.month - 1) // 3) * 3 + 1
        start_of_quarter = datetime(now.year, quarter_month, 1)
        start_of_year    = datetime(now.year, 1, 1)

        periods = {
            "weekly":    start_of_week,
            "monthly":   start_of_month,
            "quarterly": start_of_quarter,
            "yearly":    start_of_year,
            "all_time":  datetime(1900, 1, 1),   # catches every record ever saved
        }

        # Load all receipts once
        all_res = await session.execute(select(Receipt))
        all_receipts = all_res.scalars().all()

        # Robust multi-format date parser
        def parse_date(date_str):
            if not date_str:
                return None
            for fmt in ["%Y-%m-%d", "%d-%m-%Y", "%m-%d-%Y",
                        "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d",
                        "%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y"]:
                try:
                    return datetime.strptime(date_str.strip(), fmt)
                except ValueError:
                    continue
            return None

        summary = {}
        for key, period_start in periods.items():
            total      = 0.0
            tax        = 0.0
            subtotal   = 0.0
            deductible = 0.0
            count      = 0
            cat_totals = {}

            for r in all_receipts:
                dt = parse_date(r.transaction_date)
                if dt is None or dt < period_start:
                    continue

                count      += 1
                total      += r.total or 0
                tax        += r.tax or 0
                subtotal   += r.subtotal or 0
                deductible += (r.total or 0) * get_deductible_percentage(r.category or "")

                cat = r.category or "Uncategorized"
                cat_totals[cat] = cat_totals.get(cat, 0) + (r.total or 0)

            summary[key] = {
                "total":      round(total, 2),
                "tax":        round(tax, 2),
                "subtotal":   round(subtotal, 2),
                "deductible": round(deductible, 2),
                "count":      count,
                "categories": [
                    {"name": k, "total": round(v, 2)}
                    for k, v in sorted(cat_totals.items(), key=lambda x: -x[1])
                ],
            }

        return summary


@app.get("/receipts/export/excel")
async def export_excel():
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Receipt))
        receipts = result.scalars().all()
        
        data = []
        for r in receipts:
            data.append({
                "ID": r.id,
                "Merchant": r.merchant_name,
                "Date": r.transaction_date,
                "Subtotal": r.subtotal,
                "Tax": r.tax,
                "Total": r.total,
                "Currency": r.currency,
                "Category": r.category,
                "TurboTax_Mapping": get_turbotax_category(r.category),
                "Deductible_Amount": round((r.total or 0) * get_deductible_percentage(r.category), 2),
                "Notes": r.notes
            })
            
        df = pd.DataFrame(data)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Receipts')
            
        return Response(
            content=output.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": "attachment; filename=receipts_report.xlsx"}
        )


@app.get("/receipts/export/pdf")
async def export_pdf():
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Receipt))
        receipts = result.scalars().all()
        
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter)
        elements = []
        
        styles = getSampleStyleSheet()
        elements.append(Paragraph("Receipts Financial Report", styles['Title']))
        elements.append(Paragraph(f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M')}", styles['Normal']))
        elements.append(Paragraph("<br/><br/>", styles['Normal']))
        
        data = [["ID", "Merchant", "Date", "Total", "Category", "Tax"]]
        for r in receipts:
            data.append([
                r.id, 
                (r.merchant_name or "")[:20], 
                r.transaction_date or "", 
                f"{r.currency} {r.total}", 
                r.category or "", 
                r.tax or 0.0
            ])
            
        table = Table(data)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0,0), (-1,-1), 1, colors.black)
        ]))
        
        elements.append(table)
        doc.build(elements)
        
        return Response(
            content=buffer.getvalue(),
            media_type="application/pdf",
            headers={"Content-Disposition": "attachment; filename=receipts_report.pdf"}
        )


        