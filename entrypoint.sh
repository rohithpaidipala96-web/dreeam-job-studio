#!/usr/bin/env bash
# Simple entrypoint that waits for Redis (if REDIS_URL provided) and then execs the command
set -euo pipefail

if [ -n "${REDIS_URL:-}" ]; then
  echo "Waiting for Redis..."
  # parse host and port from REDIS_URL if possible
  host=$(echo "$REDIS_URL" | sed -E 's#.*://([^:/]+).*#\1#')
  port=$(echo "$REDIS_URL" | sed -E 's#.*:([0-9]+)/.*#\1#')
  # fallback values
  host=${host:-redis}
  port=${port:-6379}
  for i in {1..30}; do
    if nc -z "$host" "$port" 2>/dev/null; then
      echo "Redis available at $host:$port"
      break
    fi
    echo "Waiting for $host:$port... ($i)"
    sleep 1
  done
fi

exec "$@"
#!/bin/sh
set -e

# Simple wait-for service script (supports REDIS_URL like redis://host:port/db)
if [ -n "$REDIS_URL" ]; then
  # parse redis host:port
  REDIS_HOST=$(echo "$REDIS_URL" | sed -E 's|.*://([^:/]+):?([0-9]*)/.*|\1|')
  REDIS_PORT=$(echo "$REDIS_URL" | sed -E 's|.*://[^:/]+:([0-9]+)/.*|\1|' )
  REDIS_PORT=${REDIS_PORT:-6379}
  echo "Waiting for Redis at $REDIS_HOST:$REDIS_PORT..."
  until nc -z "$REDIS_HOST" "$REDIS_PORT"; do
    echo "Redis not available yet"
    sleep 1
  done
  echo "Redis is up"
fi

# Execute passed command
exec "$@"
