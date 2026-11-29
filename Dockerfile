FROM node:24.22.1-bookworm-slim AS frontend
WORKDIR /build
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/index.html web/tsconfig.json web/vite.config.ts ./
COPY web/src/ ./src/
COPY web/public/ ./public/
RUN npm run build

FROM python:3.11.15-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    RESOLVEOPS_WEB_ROOT=/app/web-dist \
    RESOLVEOPS_PUBLIC_DEMO=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ ./src/
COPY db/init/ ./db/init/
COPY --from=frontend /build/dist ./web-dist/
COPY container/start.sh ./start.sh
USER 10001:10001
EXPOSE 8000
CMD ["sh", "/app/start.sh"]
