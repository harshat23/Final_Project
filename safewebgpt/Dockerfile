FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# This image already holds the Chromium version that Playwright 1.66.1 needs.
FROM mcr.microsoft.com/playwright/python:v1.66.1-noble
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
COPY --from=web /web/dist ./static
RUN mkdir -p data && chown -R pwuser data
USER pwuser
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
