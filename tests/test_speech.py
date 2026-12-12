"""Optional CPU integration tests with the downloaded, unmodified sherpa-onnx models."""

import base64
import os
import wave
from pathlib import Path

import av
import numpy as np
import pytest
from conftest import DEVICE, auth
from ear.audio import ASR, Speech
from ear.server import create_app
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(
    not os.environ.get("EAR_MODELS"), reason="Set EAR_MODELS to test real speech"
)


def opus(pcm):
    encoder = av.CodecContext.create("libopus", "w")
    encoder.sample_rate = 16000
    encoder.layout = "mono"
    encoder.bit_rate = 24000
    encoder.format = "s16"
    encoder.open()
    for i in range(0, len(pcm) - 639, 640):
        samples = np.frombuffer(pcm[i : i + 640], dtype="<i2").reshape(1, -1)
        frame = av.AudioFrame.from_ndarray(samples, format="s16", layout="mono")
        frame.sample_rate = 16000
        for packet in encoder.encode(frame):
            yield bytes(packet)
    for packet in encoder.encode(None):
        yield bytes(packet)


@pytest.fixture(scope="module")
def speech():
    return Speech(Path(os.environ["EAR_MODELS"]))


def test_live_asr_speaker_opus_tts(speech, tmp_path):
    sample = Path(os.environ["EAR_MODELS"]) / ASR / "test_wavs/0.wav"
    with wave.open(str(sample)) as wavefile:
        pcm = wavefile.readframes(wavefile.getnframes())
    app = create_app(engine=speech, state_dir=tmp_path)
    with (
        TestClient(app) as client,
        client.websocket_connect("/ear", headers=auth(DEVICE)) as phone,
    ):
        assert not phone.receive_json()["ambient"]
        phone.send_json(dict(type="enroll"))
        texts = []
        for codec in ("pcm", "opus"):
            phone.send_json(dict(type="begin", codec=codec))
            packets = (
                (pcm[i : i + 640] for i in range(0, len(pcm), 640)) if codec == "pcm" else opus(pcm)
            )
            for packet in packets:
                phone.send_bytes(packet)
            phone.send_json(dict(type="end"))
            partial = False
            while True:
                event = phone.receive_json()
                if event["type"] == "partial":
                    partial |= bool(event["text"])
                    continue
                assert partial
                if codec == "pcm":
                    assert event == dict(type="voiceprint", enabled=True)
                    assert len(app.state.ear.db.get("speaker")) == 192
                else:
                    assert event["type"] == "line" and event["kind"] == "ambient"
                    texts.append(event["text"])
                break
        assert len(texts[0]) >= 8
        print("Opus", texts[0][:50])
        phone.send_json(dict(type="speak", text="你好，今天有什么安排？", id="s1"))
        data = phone.receive_json()
        assert data["type"] == "audio" and data["rate"] >= 16000
        assert len(base64.b64decode(data["pcm"])) > data["rate"]
        assert phone.receive_json()["ok"]
        phone.send_json(dict(type="forget"))
        assert not phone.receive_json()["enabled"]


def test_bundled_keyword_assets(speech):
    import sherpa_onnx as so

    root = Path("android/app/src/main/assets")
    if not (root / "kws").is_dir():
        pytest.skip("Prepare Android assets first")
    detector = so.KeywordSpotter(
        tokens=str(root / "kws/tokens.txt"),
        keywords_file=str(root / "wake.txt"),
        **{kind: str(root / "kws" / (kind + ".onnx")) for kind in ("encoder", "decoder", "joiner")},
    )
    stream = detector.create_stream()
    rate, pcm = speech.speak("你好贾维斯，贾维斯。")
    signal = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    downsampled = np.interp(np.arange(0, len(signal), rate / 16000), np.arange(len(signal)), signal)
    stream.accept_waveform(16000, np.concatenate([downsampled, np.zeros(20000)]).astype(np.float32))
    hits = []
    while detector.is_ready(stream):
        detector.decode_stream(stream)
        hit = detector.get_result(stream)
        if hit:
            hits.append(hit)
            detector.reset_stream(stream)
    print("KWS", hits)
    assert any("贾维斯" in hit for hit in hits)
