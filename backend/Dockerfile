# syntax=docker/dockerfile:1

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

# No OS packages are needed: psycopg[binary] bundles libpq, and the PyMuPDF and
# Pillow wheels bundle their native libraries. If you switch to source builds or
# enable ENABLE_PDF_OCR, add the corresponding apt package here:
#   tesseract-ocr (OCR) | libgl1 libglib2.0-0 (PyMuPDF source build)

# The build context is backend/, so these files sit at the root of the context.
COPY requirements.txt requirements-prod.txt ./
RUN pip install --no-cache-dir -r requirements-prod.txt

COPY . .

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.getenv('PORT', '8000') + '/health')" || exit 1

# Migrations are idempotent, so applying them on boot is safe. Production startup
# does not run them automatically (see app/db/database.py).
CMD ["sh", "-c", "python -m app.db.migrate && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
