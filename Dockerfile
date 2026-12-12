# MIDAS: one always-on container (Walmart, Amazon, eBay, Etsy + digital products on Gumroad/Payhip), supervised by
# ops/run_all.py.
# Runs on any free container host (Render, Fly.io, Koyeb). Mount a persistent volume at /data.
FROM python:3.12-slim
# ffmpeg: channel videos; fonts: captions and pictures; chromium: the research browser renders pages
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core chromium ca-certificates espeak-ng librsvg2-bin poppler-utils \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY midas ./midas
COPY ops ./ops
COPY hq ./hq
COPY knowledge ./knowledge
COPY vendor ./vendor
ARG KOKORO=0
RUN python -m venv /opt/kaggle && /opt/kaggle/bin/pip install --no-cache-dir kaggle six \
    && pip install --no-cache-dir "jsonschema>=4.0" "anthropic>=2.12" "cryptography>=42" pytest waitress==3.0.2 \
    && pip install --no-cache-dir -r midas/requirements-optional.txt \
    && if [ "$KOKORO" = "1" ]; then pip install --no-cache-dir kokoro soundfile; fi && useradd -m mm && mkdir -p /data && chown -R mm /data /app/midas
USER mm
ENV MINTMOGUL_DATA=/data MIDAS_DATA=/data/midas MIDAS_PORT=8787
EXPOSE 8787
CMD ["python", "ops/run_all.py"]
