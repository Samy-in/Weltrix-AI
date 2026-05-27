FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy all backend modules (build context is set to backend/)
COPY . /app

CMD ["python", "metrics_ingestion/scraper.py"]
