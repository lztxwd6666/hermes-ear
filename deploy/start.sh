#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -e .env ]; then
    if [ "$#" -eq 0 ]; then
        echo 'Usage: ./deploy/start.sh <phone-reachable-host> [--timezone Region/City] [--provider name --model model --base-url URL]' >&2
        exit 2
    fi
    python3 deploy/setup.py "$@"
elif [ "$#" -ne 0 ]; then
    echo 'Already configured. Run ./deploy/start.sh without arguments to keep this instance.' >&2
    exit 2
fi
docker compose build voice
if ! grep -q '^model:' runtime/hermes/config.yaml; then
    docker compose run --no-deps --rm hermes model
fi
docker compose up -d
./deploy/pair.sh
echo 'Speech weights download on first use. Check readiness with docker compose ps.'
