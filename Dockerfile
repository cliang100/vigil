FROM python:3.12-slim

WORKDIR /app
RUN useradd --create-home vigil
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY vigil vigil

USER vigil
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')"
CMD ["uvicorn", "vigil.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
