import base64
import time

import pytest
from conftest import BRIDGE, DEVICE, auth
from ear.server import create_app
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect


class MockSpeech:
    def create_stream(self):
        return object()

    def transcribe(self, stream, pcm, final):
        return "天气晴朗"

    def embedding(self, pcm):
        return [1.0, 0.0]

    def speak(self, text):
        return 16000, b"\x01\x00" * 300


def test_verified_wake_uses_timestamp_on_asr_mismatch(tmp_path):
    class Misspelt(MockSpeech):
        def transcribe(self, stream, pcm, final):
            return "任务进度" if len(pcm) == 640 else "误听的名字任务进度"

    with (
        TestClient(create_app(engine=Misspelt(), state_dir=tmp_path)) as client,
        client.websocket_connect("/ear", headers=auth(DEVICE)) as phone,
    ):
        phone.receive_json()
        phone.send_json(dict(type="begin", codec="pcm"))
        phone.send_bytes(bytes(6400))
        phone.send_json(dict(type="wake", lastTokenMs=100))
        phone.send_json(dict(type="end"))
        assert phone.receive_json()["type"] == "partial"
        assert phone.receive_json()["text"] == "任务进度"
        assert phone.receive_json()["text"] == "目前没有任务。"


@pytest.fixture
def api(tmp_path):
    app = create_app(engine=MockSpeech(), state_dir=tmp_path)
    with TestClient(app) as client:
        yield client


def test_reject_wrong_channel_and_missing_credentials(api):
    for path, headers in (
        ("/bridge", auth(DEVICE)),
        ("/ear", auth(BRIDGE)),
        ("/ear", {}),
    ):
        with (
            pytest.raises(WebSocketDisconnect),
            api.websocket_connect(path, headers=headers),
        ):
            pytest.fail("authenticated wrong endpoint")


def test_chat_and_gateway_disconnect(api):
    with api.websocket_connect("/ear", headers=auth(DEVICE)) as phone:
        assert not phone.receive_json()["online"]
        with api.websocket_connect("/bridge", headers=auth(BRIDGE)) as gateway:
            assert phone.receive_json()["online"]
            request = dict(type="turn", id="job-12345", mode="new", text="独立任务")
            phone.send_json(request)
            assert phone.receive_json()["kind"] == "user"
            assert phone.receive_json()["job"]["status"] == "running"
            assert gateway.receive_json()["chat"] == "job-12345"
            assert phone.receive_json()["kind"] == "assistant"
            assert phone.receive_json()["type"] == "ack"
            phone.send_json(request)
            assert phone.receive_json()["type"] == "ack"
            # Let the server see the disconnect before TestClient cancels its ASGI task.
            gateway.close()
            assert not phone.receive_json()["online"]
            assert phone.receive_json()["job"]["status"] == "unknown"


def test_approval_requires_exact_id_and_one_tap(api):
    with (
        api.websocket_connect("/bridge", headers=auth(BRIDGE)) as gateway,
        api.websocket_connect("/ear", headers=auth(DEVICE)) as phone,
    ):
        assert phone.receive_json()["online"]
        req = dict(type="approval", id="q1", text="允许一次？", expires=int(time.time()) + 60)
        gateway.send_json(req)
        assert gateway.receive_json()["id"] == "q1"
        assert phone.receive_json() == req
        phone.send_json(dict(type="approval", id="wrong", allow=True))
        assert phone.receive_json()["type"] == "error"
        phone.send_json(dict(type="approval", id="q1", allow=False))
        assert gateway.receive_json() == dict(type="decision", id="q1", allow=False)
        gateway.send_json(dict(type="closed", id="q1"))
        assert phone.receive_json()["type"] == "closed"


def test_result_reading_version(api):
    with (
        api.websocket_connect("/bridge", headers=auth(BRIDGE)) as gateway,
        api.websocket_connect("/ear", headers=auth(DEVICE)) as phone,
    ):
        phone.receive_json()
        gateway.send_json(dict(type="result", id="news-id", chat="notice", text="明天有雨"))
        message = phone.receive_json()
        assert message["cue"] and message["job"]["unread"] == 1
        phone.send_json(dict(type="read", job="news-id"))
        reading = phone.receive_json()
        assert reading["manual"] and reading["reading"]["rev"] == 1
        phone.send_json(dict(type="speak", id="utterance", text=reading["text"]))
        assert len(base64.b64decode(phone.receive_json()["pcm"])) == 600
        assert phone.receive_json()["ok"]
        phone.send_json(dict(type="heard", job="news-id", rev=0))
        phone.send_json(dict(type="heard", job="news-id", rev=1))
        assert phone.receive_json()["job"]["unread"] == 0


def test_pause_aborts_enrollment_and_inflight_audio(api):
    with api.websocket_connect("/ear", headers=auth(DEVICE)) as phone:
        phone.receive_json()
        phone.send_json(dict(type="enroll"))
        phone.send_json(dict(type="begin", codec="pcm", wake=True))
        phone.send_bytes(bytes(640))
        phone.send_json(dict(type="discard"))
        phone.send_json(dict(type="end"))
        phone.send_json(dict(type="begin", codec="pcm"))
        phone.send_bytes(bytes(640))
        phone.send_json(dict(type="end"))
        assert phone.receive_json()["type"] == "partial"
        assert phone.receive_json()["kind"] == "ambient"
        phone.send_json(dict(type="clear"))
        assert phone.receive_json()["type"] == "reset"
    with api.websocket_connect("/ear", headers=auth(DEVICE)) as phone:
        hello = phone.receive_json()
        assert not hello["voiceprint"] and not hello["history"]


def test_confirm_candidate_once(api):
    ear = api.app.state.ear
    ear.candidates["c1"] = "更新行程"
    with (
        api.websocket_connect("/bridge", headers=auth(BRIDGE)) as gateway,
        api.websocket_connect("/ear", headers=auth(DEVICE)) as phone,
    ):
        assert "c1" in phone.receive_json()["proposals"]
        phone.send_json(dict(type="proposal", id="c1", accept=True))
        assert phone.receive_json()["kind"] == "user"
        assert phone.receive_json()["job"]["id"] == "c1"
        assert gateway.receive_json()["text"] == "更新行程"
        assert phone.receive_json()["kind"] == "assistant"
        assert phone.receive_json()["type"] == "resolved"
        phone.send_json(dict(type="proposal", id="c1", accept=True))
        phone.send_json(dict(type="history", before=100))
        assert phone.receive_json()["type"] == "history"
