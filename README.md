# ReceiptOCR

This is an AI-powered receipt management and tax preparation assistant
A FastAPI service that extracts structured data from receipt images using GPT-4o-mini's vision API. Upload one or several receipt photos, get back clean JSON — merchant, date, totals, currency, and a suggested tax category.

---

## Background

Before landing on the current approach, I went through two rounds of traditional OCR pipelines — both are archived in `prev_ocr/`.

**Round 1 — Tesseract, no preprocessing (`prev_main.py`)**  
Basic setup: open the image, run `pytesseract.image_to_string()`, return the string. Works fine on clean, high-res scans. On anything taken with a phone — slightly off-angle, uneven lighting, thin thermal paper font — output was inconsistent at best. Numbers would merge, merchant names would get garbled, and the occasional line would just disappear entirely out of the extracted text.

**Round 2 — Tesseract with heavy preprocessing (`prev_main2.py`)**  
Tried to fix the quality issues by building a preprocessing pipeline with OpenCV:
- `fastNlMeansDenoisingColored` to reduce noise
- 2x upscale with bicubic interpolation
- Bilateral filter to preserve edges while smoothing
- CLAHE for adaptive contrast enhancement
- Morphological open/close to clean up speckles
- Otsu thresholding to binarize

This helped on some images, but made others worse. CLAHE would sometimes blow out low-contrast text on thermal receipts. The binarization step would drop faint characters entirely. And none of it addressed the fundamental problem: even with clean text extracted, you still had to parse it — splitting lines, finding the total, guessing the date format, figuring out which number is tax vs. subtotal. That parsing logic was fragile and receipt-layout-dependent.

EasyOCR was also tested briefly and had similar issues on cluttered or slightly blurry images, with the added cost of running a neural net locally just to still return raw text you'd have to parse.

**The actual problem** wasn't OCR accuracy in isolation — it was that raw text extraction and structured data extraction are two different problems. Solving the first doesn't automatically solve the second. Switching to GPT-4o-mini with a structured output schema solves both in one step: it reads the image, understands the layout regardless of how cluttered or blurry it is, and returns typed fields directly.

---



## What it does

Traditional OCR pipelines output raw text and leave you to parse it. This service skips that entirely. The image goes straight to GPT-4o-mini with a structured output schema, so you always get typed, validated JSON back instead of a string you have to clean up yourself.

A few things the service handles on top of the basic extraction:

- **Batch uploads** — POST multiple files in one request, they're processed concurrently
- **Duplicate detection** — checks both filename and SHA-256 content hash so the same receipt doesn't slip through twice
- **Field validation** — flags receipts where merchant name, date, or total couldn't be extracted
- **Tax categorization** — suggests a CRA/IRS-aligned expense category based on the line items
- **No storage** — files hit the `/temp` folder, get processed, then are deleted immediately

There's also a minimal web UI at `/` if you want to test it without writing curl commands.

---

## Project structure

```
ReceiptOCR/
├── ocr.py            # FastAPI app — core endpoints, async OCR orchestration
├── schemas.py        # Pydantic model for structured GPT-4o-mini output
├── helpers.py        # Validation logic + SHA-256 duplicate detection
├── templates/
│   └── index.html    # Drag-and-drop web interface
├── temp/             # Transient file storage (auto-cleaned after each request)
├── pyproject.toml    # Project metadata and dependencies
└── .env              # Environment variables (not committed)
```

### Request flow

```
POST /extract_text
  → save uploaded files to /temp (async, parallel)
  → deduplicate by filename + SHA-256 hash
  → run GPT-4o-mini vision on each unique file (max 5 concurrent)
  → validate extracted fields
  → delete temp files
  → return JSON results
```

---

## 🚀 Getting Started

### Prerequisites

- Python **3.13+**
- An **OpenAI API key** with access to `gpt-4o-mini`
- [`uv`](https://github.com/astral-sh/uv) (recommended) or `pip`

### Installation

**1. Clone the repository**

```bash
git clone https://github.com/your-username/receipt-ocr.git
cd receipt-ocr

# install deps (uv is faster, but pip works too)
uv sync
# or: pip install -r requirements.txt
```

Add your key to a `.env` file:

```
OPENAI_API_KEY=sk-...
```

Start the server:

```bash
uvicorn ocr:app --reload
```

App runs at `http://localhost:8000`.

---

## API

### GET /

Serves the web UI.

---

### POST /extract_text

Accepts one or more receipt images as `multipart/form-data`.

```bash
curl -X POST http://localhost:8000/extract_text \
  -F "files=@receipt1.jpg" \
  -F "files=@receipt2.jpg"
```

Response:

```json
{
  "results": [
    {
      "filename": "receipt1.jpg",
      "status": "valid",
      "data": {
        "merchant_name": "Whole Foods Market",
        "transaction_date": "2024-03-15",
        "subtotal": "42.50",
        "tax": "3.40",
        "total": "45.90",
        "currency": "USD",
        "category": "Groceries",
        "is_receipt": true
      },
      "validation": {
        "is_valid": true,
        "missing_fields": [],
        "message": "Receipt looks good"
      }
    },
    {
      "filename": "receipt2.jpg",
      "status": "flagged",
      "message": "FLAGGED: Duplicate receipt content"
    }
  ]
}
```

Possible statuses:

| Status    | Meaning                                                              |
|-----------|----------------------------------------------------------------------|
| `valid`   | Extracted and passed validation                                      |
| `invalid` | Extracted but missing required fields (merchant, date, total)        |
| `flagged` | Duplicate — same filename or identical content hash as another upload |

---

## Concurrency

OpenAI requests are capped at 5 concurrent calls via `asyncio.Semaphore(5)`. File saves are async (`aiofiles`) so uploading a batch of files doesn't block the event loop. Adjust the semaphore limit if your API tier supports more throughput.

---

## Environment variables

| Variable         | Required | Notes                   |
|------------------|----------|-------------------------|
| `OPENAI_API_KEY` | Yes      | Must have vision access |

---

## Dependencies

| Package             | Purpose                         |
|---------------------|---------------------------------|
| `fastapi`           | Async web framework             |
| `uvicorn`           | ASGI server                     |
| `openai`            | GPT-4o-mini Vision API client   |
| `aiofiles`          | Async file I/O                  |
| `python-dotenv`     | Environment variable loading    |
| `jinja2`            | HTML templating for the web UI  |
| `python-multipart`  | Multipart form data parsing     |
| `pillow`            | Image processing support        |
| `httpx`             | Async HTTP client               |

---

## Roadmap

- PDF receipt support
- JSON/CSV export
- Auth / per-user API keys
- Optional receipt history with opt-in storage
- Webhook callbacks for async batch jobs

---

## License

MIT
