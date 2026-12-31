# 1. Build the frontend.
FROM node:24-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# 2. Install the Python packages from the lock file.
FROM python:3.13-slim AS packages
COPY --from=ghcr.io/astral-sh/uv:0.14 /uv /bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-python-downloads --compile-bytecode

# 3. The image that runs. Same folder layout as the repository, so the code finds db/ and frontend/dist.
FROM python:3.13-slim
RUN useradd --system --no-create-home app
WORKDIR /app/backend
COPY --from=packages /app/backend/.venv .venv
COPY backend/flightlog flightlog
COPY db /app/db
COPY --from=frontend /build/dist /app/frontend/dist
ENV PATH="/app/backend/.venv/bin:$PATH"
USER app
EXPOSE 8000
# No access log: it would hold little but a line per minute from the health check.
CMD ["uvicorn", "flightlog.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
