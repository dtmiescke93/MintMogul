# MintMogul: always-on runtime (storefront + hourly business cycle + social sales team).
# Runs on any free container host (Render, Fly.io, Koyeb). Mount a persistent volume at /data.
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml policy.toml ./
COPY mintmogul ./mintmogul
COPY catalog ./catalog
RUN pip install --no-cache-dir ".[llm,cdp]" waitress==3.0.2 && useradd -m mm && mkdir -p /data && chown mm /data
USER mm
ENV MINTMOGUL_DATA=/data PORT=8080 MINTMOGUL_CYCLE_MINUTES=60 MINTMOGUL_SOCIAL_MINUTES=10
EXPOSE 8080
CMD ["python", "-m", "mintmogul", "run"]
