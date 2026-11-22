# MintMogul storefront: runs on any free container host (Fly.io, Render, Railway, Koyeb).
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml policy.toml ./
COPY mintmogul ./mintmogul
COPY catalog ./catalog
RUN pip install --no-cache-dir . waitress==3.0.2 && useradd -m mm && mkdir -p /data && chown mm /data
USER mm
ENV MINTMOGUL_DATA=/data PORT=8080
EXPOSE 8080
# Build the catalog once at start (idempotent), then serve with a production WSGI server.
CMD python -m mintmogul cycle --steps recover,discover,predict,build,list,report >/data/last_cycle.json 2>&1; \
    python -c "import os; from waitress import serve; from mintmogul.server import App; from mintmogul.agents import Company; serve(App(Company()), host='0.0.0.0', port=int(os.environ['PORT']))"
