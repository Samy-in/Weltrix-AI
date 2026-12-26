FROM python:3.13-slim

WORKDIR /app

COPY metrics_ingestion/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

# Copy all backend modules (build context is set to backend/)
COPY . /app

CMD ["python", "metrics_ingestion/scraper.py"]
