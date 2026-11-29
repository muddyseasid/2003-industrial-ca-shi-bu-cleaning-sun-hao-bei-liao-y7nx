FROM python:3.12-slim
WORKDIR /app
ENV PYTHONPATH=/app/src PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 APP_STATE=/var/lib/workbench
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && mkdir -p "$APP_STATE" && chown 10001:10001 "$APP_STATE"
COPY src ./src
COPY sample_data ./sample_data
COPY tests ./tests
COPY pyproject.toml ./pyproject.toml
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "rag_cycle.webapi:app", "--host", "0.0.0.0", "--port", "8000"]
