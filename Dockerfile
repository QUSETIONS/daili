FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN pip install --no-cache-dir --upgrade pip

COPY pyproject.toml README.md /app/
COPY src /app/src

RUN pip install --no-cache-dir ".[all]"

EXPOSE 8000

CMD ["proxy-pool", "api", "--host", "0.0.0.0", "--port", "8000"]
