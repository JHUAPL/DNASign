# -----------------------
# src/sequencer/Dockerfile
# -----------------------

FROM python:3.13-slim

WORKDIR /app
RUN mkdir -p /logs

COPY pyproject.toml setup.py requirements.txt ./
COPY src ./src

RUN pip install --no-cache-dir build && \
    pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir .

COPY src/common ./common
COPY src/sequencer ./sequencer

EXPOSE 8080

CMD ["uvicorn", "src.sequencer.backend.backend:app", "--host", "0.0.0.0", "--port", "8080"]
