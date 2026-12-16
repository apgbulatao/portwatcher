# Port Disruption Monitor: FastAPI service plus the web page, on a small CPU-only server.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY portwatch/ portwatch/
COPY site/ site/
COPY data/ data/
COPY ports.json .

# Build the SQLite database and the page data from the committed CSVs.
RUN python -m portwatch.export

RUN useradd --create-home app && chown -R app /app
USER app

EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status == 200 else 1)"
CMD ["sh", "-c", "uvicorn portwatch.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
