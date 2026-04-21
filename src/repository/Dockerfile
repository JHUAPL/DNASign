# -----------------------
# src/repository/Dockerfile
# -----------------------

FROM python:3.13-slim

WORKDIR /app
RUN mkdir -p /logs

# ENV PYTHONPATH="${PYTHONPATH}:/app/src"

COPY pyproject.toml setup.py requirements.txt ./
COPY src ./src

RUN pip install --no-cache-dir build && \
    pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir .

COPY src/common ./common
COPY src/repository ./repository
COPY data/ ./data

EXPOSE 8000

CMD ["uvicorn", "src.repository.backend.backend:app", "--host", "0.0.0.0", "--port", "8000"]
