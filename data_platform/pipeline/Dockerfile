FROM python:3.12-slim

WORKDIR /app/pipeline
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py db.py bronze_schema.py ./
COPY sql ./sql

CMD ["python", "main.py"]
