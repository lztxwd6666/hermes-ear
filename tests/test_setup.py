import base64
import hashlib
import json
import ssl
import stat

import pytest

from deploy.setup import setup


def test_private_setup_with_named_provider(tmp_path):
    setup(
        tmp_path,
        "192.0.2.10",
        "Asia/Shanghai",
        provider="lab",
        model="demo/chat",
        base_url="https://example.org/v1",
        api_key="unit-test-key",
    )
    private = tmp_path / "runtime"
    cfg = (private / "hermes/config.yaml").read_text()
    env = private / "hermes/.env"
    assert "provider: lab" in cfg and "ear_voice:" in cfg
    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert "unit-test-key" not in cfg
    assert "unit-test-key" in env.read_text()
    qr = (private / "pair.json").read_text()
    assert "unit-test-key" not in qr
    certificate = ssl.PEM_cert_to_DER_cert((private / "tls/cert.pem").read_text())
    pair = json.loads(qr)
    assert base64.b64decode(pair["pin"]) == hashlib.sha256(certificate).digest()
    assert pair["url"] == "wss://192.0.2.10:8090/ear"
    assert "EAR_DEVICE_KEY=" + pair["key"] in (tmp_path / ".env").read_text()
    with pytest.raises(SystemExit):
        setup(tmp_path, "localhost", "UTC")
    assert qr == (private / "pair.json").read_text()


def test_setup_guards_host(tmp_path):
    with pytest.raises(SystemExit):
        setup(tmp_path, "192.0.2.1:443", "UTC")
    assert not (tmp_path / "runtime").exists()
