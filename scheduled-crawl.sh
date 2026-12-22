#!/bin/sh
# Run by launchd, which starts with a bare PATH.
set -e
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$(dirname "$0")"
date
colima status 2>/dev/null || colima start
docker start jobradar-db-1
for _ in $(seq 60); do
    docker exec jobradar-db-1 pg_isready -q -U radar -h 127.0.0.1 && break
    sleep 1
done
uv run --no-dev radar crawl
