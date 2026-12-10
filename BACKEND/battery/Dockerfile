FROM node:24-bookworm-slim AS frontend
WORKDIR /ui
COPY FRONTEND/package*.json ./
RUN npm ci
COPY FRONTEND/ ./
RUN npm run build

FROM python:3.12.10-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /fleet
COPY BACKEND/battery/requirements.lock ./
RUN pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml ./
COPY BACKEND/battery/src ./BACKEND/battery/src
COPY AI/battery/src ./AI/battery/src
RUN pip install --no-cache-dir --no-build-isolation --no-deps -e .
COPY BACKEND/battery/configs ./BACKEND/battery/configs
COPY AI/battery/configs ./AI/battery/configs
COPY DATABASE ./DATABASE
COPY --from=frontend /ui/dist ./FRONTEND/dist
RUN useradd --create-home --uid 10001 battery && mkdir /storage && chown battery:battery /storage
USER battery

