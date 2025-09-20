# DreamJob Studio — Developer README

Quick start (Docker)

1. Build and run locally with Redis (development):

```bash
# from project root
make dev
```

This runs the API on http://localhost:8000 and Redis at 6379. The app will use `REDIS_URL=redis://redis:6379/0` inside docker-compose.

2. Run tests inside the container:

```bash
make test
```

3. Run the background worker (scheduler) in docker-compose:

```bash
docker compose up worker
```

4. Metrics

Prometheus metrics are exposed at `http://localhost:8000/metrics` (if `prometheus_client` is installed).

To run the background worker locally without Docker:

```bash
# from the repo root
./web/.venv/bin/python -m api.worker
```

Environment variables

- `REDIS_URL` - optional. If set, app will attempt to use Redis for caching. Example: `redis://localhost:6379/0`.

Notes

- The project includes a GitHub Actions workflow `.github/workflows/ci.yml` which runs tests on push/PR.
- For production, replace the in-memory cache with a shared Redis instance and consider configuring TTLs and monitoring.
 - API keys and rate limiting can be set via `API_KEYS` (semicolon-separated) and `RATE_LIMIT_PER_MIN` env vars in docker-compose.
