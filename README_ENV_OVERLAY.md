# Baseliner Docker env overlay

This overlay updates `docker-compose.yml` so the `api` service reads critical settings
from environment variables (usually via a repo-root `.env` file).

## Why
The previous compose file hard-coded `BASELINER_ADMIN_KEY` / peppers, which meant your `.env`
values were ignored. If peppers differ between runs, device tokens can become invalid and
the agent may see `403 Forbidden` when calling `/api/v1/device/policy`.

## How to use

1. Copy the example file to `.env` in the repo root and edit values:

   ```bash
   cp .env.docker.example .env
   ```

2. Start stack (add your nginx/certbot file if you use it):

   ```bash
   docker compose -f docker-compose.yml up -d --build
   # or
   docker compose -f docker-compose.yml -f docker-compose.nginx-certbot.yml up -d --build
   ```

3. Verify the api container has the values you expect:

   ```bash
   docker compose exec api env | egrep 'DATABASE_URL|BASELINER_ADMIN_KEY|BASELINER_TOKEN_PEPPER|SERVICE_API_KEY_PEPPER|RATE_LIMIT_BACKEND|RATE_LIMIT_REDIS_URL'
   ```

Notes:
- Changing `BASELINER_TOKEN_PEPPER` will invalidate existing device auth tokens. For a fresh
  dev reset, wipe the DB volume (see your usual dev reset steps) then re-enroll devices.
- For shared rate limiting across containers, set `RATE_LIMIT_BACKEND=redis` in `.env`.
