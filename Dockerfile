# One container: React build served by FastAPI. Railway sets $PORT; mount a volume at /data
# and set OEE_DATABASE_URL=sqlite:////data/oee.db to keep master decisions and the AI cache.
FROM node:22-slim AS web
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Prototype for the jury: no login/password, roles are switched in the header. On a plant set OEE_DEMO_MODE=false.
ENV OEE_DEMO_MODE=true
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY KDR_OEE_Teams/ KDR_OEE_Teams/
COPY --from=web /app/frontend/dist frontend/dist
WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "uvicorn --factory app.main:create_app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
