# MintMogul + MIDAS: one always-on container. MintMogul (storefront + hourly cycle + social team) and
# MIDAS (sells anything legal: books, digital, POD, affiliate, AI channels...), both supervised by ops/run_all.py.
# Runs on any free container host (Render, Fly.io, Koyeb). Mount a persistent volume at /data.
FROM python:3.12-slim
# pytest: every product must pass its own tests on the server before it can be sold (QA gate)
# ffmpeg: video ads + AI channels; fonts: captions, covers, mockups; chromium: Goldloop's browser renders pages
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core chromium ca-certificates espeak-ng librsvg2-bin poppler-utils \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml policy.toml ./
COPY mintmogul ./mintmogul
COPY catalog ./catalog
COPY midas ./midas
COPY ops ./ops
COPY hq ./hq
COPY knowledge ./knowledge
COPY vendor ./vendor
ARG KOKORO=0
RUN pip install --no-cache-dir ".[llm,cdp]" waitress==3.0.2 "pytest>=8" \
    && pip install --no-cache-dir -r midas/requirements-optional.txt \
    && if [ "$KOKORO" = "1" ]; then pip install --no-cache-dir kokoro soundfile; fi && useradd -m mm && mkdir -p /data && chown -R mm /data /app/midas
USER mm
ENV MINTMOGUL_DATA=/data PORT=8080 MINTMOGUL_CYCLE_MINUTES=60 MINTMOGUL_SOCIAL_MINUTES=10
ENV MIDAS_DATA=/data/midas MIDAS_PORT=8787
EXPOSE 8080 8787
CMD ["python", "ops/run_all.py"]
