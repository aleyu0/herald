FROM python:3.12-slim-bookworm
# pyzbar needs the zbar system library to read QR codes
RUN apt-get update && apt-get install -y --no-install-recommends libzbar0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
CMD uvicorn server:app --host 0.0.0.0 --port ${PORT:-10000}
