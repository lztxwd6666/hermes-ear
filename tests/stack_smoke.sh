#!/usr/bin/env bash
# Test in a new directory using only the local speech weights and a fixture LLM.
set -euo pipefail
cd "$(dirname "$0")/.."
models="$(realpath "${EAR_MODELS:?Supply a prepared EAR_MODELS directory}")"
work="$(mktemp -d)"
project="ear-test-$$"
export TEST_CA="$work/runtime/tls/cert.pem" TEST_URL="wss://127.0.0.1:18092/ear"
unset EAR_BRIDGE_KEY EAR_DEVICE_KEY
python - "$work" <<'PY'
from deploy.setup import setup
from pathlib import Path
import sys
root = Path(sys.argv[1])
setup(root,"127.0.0.1","Asia/Shanghai",provider="localtest",model="ear-fixture",
      base_url="http://fixture:18091/v1",api_key="test-fixture")
PY
sed -e 's/".*:8090:8090"/"127.0.0.1:18092:8090"/' -e 's/EAR_DOWNLOAD_MODELS: "1"/EAR_DOWNLOAD_MODELS: "0"/' \
    -e "s|models:/models|$models:/models:ro|" -e "s|./hermes-plugin/ear:|$PWD/hermes-plugin/ear:|" \
    -e "s|build: ./voice-server|build: $PWD/voice-server|" compose.yaml > "$work/compose.yaml"
cat > "$work/fixture.yaml" <<EOF
services:
  fixture:
    image: hermes-ear-voice:0.2
    command: ["python","-m","uvicorn","fixture_model:app","--host","0.0.0.0","--port","18091"]
    volumes: ["$PWD/tests/fixture_model.py:/app/fixture_model.py:ro"]
EOF
stack() { docker compose --env-file "$work/.env" -p "$project" -f "$work/compose.yaml" -f "$work/fixture.yaml" "$@"; }
cleanup() {
    if [ "$?" != 0 ]; then stack logs --tail=25; fi
    stack down -v
    rm -rf "$work"
}
trap cleanup EXIT
stack build voice
stack up -d
python - <<'PY'
import ssl,os,json,time,urllib.request
tls=ssl.create_default_context(cafile=os.environ['TEST_CA'])
for i in range(75):
    try:
        with urllib.request.urlopen("https://127.0.0.1:18092/health",context=tls,timeout=3) as r:
            if all(json.load(r).values()): break
    except OSError: pass
    time.sleep(2)
else: raise SystemExit("Stack not ready")
PY
export EAR_DEVICE_KEY="$(python -c 'import json,sys;print(json.load(open(sys.argv[1]))["key"])' "$work/runtime/pair.json")"
python tests/gateway_smoke.py
