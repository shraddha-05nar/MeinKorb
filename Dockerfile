FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements-optional.txt
COPY src ./src
COPY frontend ./frontend
COPY docs ./docs
COPY app.py ./
ENV PORT=8000
EXPOSE 8000
CMD ["sh","-c","uvicorn src.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
