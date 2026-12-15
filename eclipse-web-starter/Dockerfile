# Single-container mode: build the browser app, then serve it and FastAPI together.
FROM node:22-alpine AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json ./package.json
RUN npm install
COPY frontend/ ./
ARG VITE_BASE=/
ARG VITE_CESIUM_ION_TOKEN=
ENV VITE_BASE=${VITE_BASE} \
    VITE_CESIUM_ION_TOKEN=${VITE_CESIUM_ION_TOKEN}
RUN npm run build

FROM python:3.11-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ECLIPSE_DATA_DIR=/opt/eclipse/data \
    ECLIPSE_ORIGINAL_SERVER=/opt/eclipse/original/Server.py \
    ECLIPSE_FRONTEND_DIR=/opt/eclipse/static \
    ECLIPSE_ALLOW_DOWNLOAD=0
WORKDIR /opt/eclipse
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY backend/original/Server.py ./original/Server.py
COPY backend/original/LICENSE ./original/LICENSE
COPY --from=frontend-build /build/frontend/dist ./static
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
