"""Create a new private instance. Never edits ~/.hermes or overwrites an existing pairing."""

import argparse
import base64
import getpass
import hashlib
import ipaddress
import json
import os
import re
import secrets
import ssl
import subprocess
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


def provider_config(name, model, base_url):
    if not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
        raise SystemExit("Use a lowercase provider name, starting with a letter")
    url = json.dumps(base_url.rstrip("/"))
    selected = json.dumps(model)
    return f"""model:
  provider: {name}
  default: {selected}
  base_url: {url}
providers:
  {name}:
    model: {selected}
    default_model: {selected}
    base_url: {url}
    key_env: HERMES_MODEL_API_KEY
    discover_models: false
auxiliary:
  ear_voice:
    provider: custom
    model: {selected}
    base_url: {url}
    api_key: ${{HERMES_MODEL_API_KEY}}
"""


def setup(
    root: Path,
    host: str,
    zone: str,
    *,
    base_url=None,
    model=None,
    api_key=None,
    provider="private",
):
    ZoneInfo(zone)
    config = ""
    if base_url or model or api_key:
        url = urlsplit(base_url or "")
        if (
            url.scheme not in ("http", "https")
            or not url.hostname
            or url.username
            or url.query
            or url.fragment
        ):
            raise SystemExit("Specify an OpenAI-compatible API base URL")
        if not model or not api_key or not re.fullmatch(r"[a-zA-Z0-9_.:/+@-]+", api_key):
            raise SystemExit(
                "Specify a model and an API key. For other key formats, use hermes model."
            )
        config = provider_config(provider, model, base_url)
    try:
        address = ipaddress.ip_address(host)
        alt = f"IP:{address}"
        if address.version == 6:
            host = f"[{address}]"
    except ValueError:
        if not re.fullmatch(r"[a-zA-Z0-9.-]+", host):
            raise SystemExit(
                "Provide a DNS name or IP reachable by the phone, without scheme or port"
            ) from None
        alt = "DNS:" + host
    os.umask(0o077)
    if (root / ".env").exists() or (root / "runtime").exists():
        raise SystemExit(
            "Existing instance detected. Keep .env and runtime together; no files changed."
        )
    tls = root / "runtime/tls"
    tls.mkdir(parents=True)
    (root / "runtime/hermes/plugins/ear").mkdir(parents=True)
    (root / "runtime/voice").mkdir()
    device, bridge = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    subprocess.run(
        [
            "openssl",
            "req",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:prime256v1",
            "-x509",
            "-sha256",
            "-days",
            "365",
            "-nodes",
            "-subj",
            "/CN=Hermes Ear",
            "-addext",
            "subjectAltName=DNS:voice,DNS:localhost,IP:127.0.0.1," + alt,
            "-keyout",
            str(tls / "key.pem"),
            "-out",
            str(tls / "cert.pem"),
        ],
        check=True,
    )
    pem = (tls / "cert.pem").read_text()
    (root / "runtime/hermes/ear-cert.pem").write_text(pem)
    pin = base64.b64encode(hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).digest()).decode()
    (root / ".env").write_text(
        f"EAR_DEVICE_KEY={device}\nEAR_BRIDGE_KEY={bridge}\nEAR_TIMEZONE={zone}\n"
        f"EAR_UID={os.getuid() or 1000}\nEAR_GID={os.getgid() or 1000}\n"
    )
    (root / "runtime/hermes/ear-cert.pem").chmod(0o644)
    (root / "runtime/pair.json").write_text(
        json.dumps(
            {"url": f"wss://{host}:8090/ear", "key": device, "pin": pin},
            separators=(",", ":"),
        )
    )
    if base_url:
        (root / "runtime/hermes/.env").write_text(f"HERMES_MODEL_API_KEY={api_key}\n")
    (root / "runtime/hermes/config.yaml").write_text(
        config
        + """plugins:
  enabled: [ear]
  hook_callback_timeout: 100
gateway:
  platforms:
    ear:
      enabled: true
display:
  tool_progress: "off"
approvals:
  timeout: 100
security:
  approval:
    transport: ear
    transport_fallback: deny
"""
    )
    print(
        "Instance ready. Run docker compose up -d."
        if config
        else "Instance ready. Configure Hermes, then run docker compose up -d."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("host", help="DNS name or IP reachable from the phone")
    parser.add_argument("--timezone", default="Asia/Shanghai")
    parser.add_argument("--base-url", help="OpenAI-compatible API base URL")
    parser.add_argument("--model", help="Model name at that endpoint")
    parser.add_argument("--provider", default="private", help="Named Hermes provider")
    args = parser.parse_args()
    key = getpass.getpass("Model API key: ") if args.base_url and args.model else None
    setup(
        Path(__file__).resolve().parents[1],
        args.host,
        args.timezone,
        base_url=args.base_url,
        model=args.model,
        api_key=key,
        provider=args.provider,
    )
