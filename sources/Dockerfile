FROM python:3.12-slim

WORKDIR /workspace

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/workspace

COPY sources/requirements.txt ./sources/requirements.txt
RUN pip install --no-cache-dir -r sources/requirements.txt

COPY sources ./sources

CMD ["uvicorn", "sources.lab.app.main:app", "--host", "0.0.0.0", "--port", "8100"]
