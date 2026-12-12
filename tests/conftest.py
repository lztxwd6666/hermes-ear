import pytest

DEVICE = "device-" + "x" * 32
BRIDGE = "bridge-" + "y" * 32


def auth(key):
    return {"Authorization": "Bearer " + key}


@pytest.fixture(autouse=True)
def private_instance(monkeypatch):
    monkeypatch.setenv("EAR_DEVICE_KEY", DEVICE)
    monkeypatch.setenv("EAR_BRIDGE_KEY", BRIDGE)
    monkeypatch.setenv("EAR_TIMEZONE", "Asia/Shanghai")
