FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt requirements-dev.txt ./
# CPU wheels keep the image small. For NVIDIA GPUs, drop the extra index and use a CUDA base image.
RUN pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt \
 && useradd --system --uid 10001 --home /srv app && mkdir /data && chown app /data
COPY backend backend
COPY ml ml
COPY database database
COPY knowledge_base knowledge_base
COPY scripts scripts
ENV NEO_DATA_DIR=/data
VOLUME /data
USER app
WORKDIR /srv/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=4)"
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
