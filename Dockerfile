FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data
RUN apt-get update && apt-get install -y --no-install-recommends \
        libreoffice-writer-nogui fontconfig && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY brand/fonts/ /usr/local/share/fonts/bhasvic/
RUN fc-cache -f
COPY brand/ brand/
COPY converter/ converter/
COPY app/ app/
RUN useradd -m -u 1000 conv && mkdir -p /data && chown conv /data
USER conv
VOLUME /data
EXPOSE 8080
HEALTHCHECK CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8080/healthz')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
