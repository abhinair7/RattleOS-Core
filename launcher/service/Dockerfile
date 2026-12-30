FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir "pydantic>=2" numpy fastapi uvicorn
COPY src ./src
COPY web ./web
COPY company ./company
ENV PYTHONPATH=/app/src PORT=8080
RUN useradd --create-home runner && mkdir /app/log && chown runner /app/log
USER runner
CMD ["sh", "-c", "exec uvicorn service.api:app --host 0.0.0.0 --port $PORT"]
