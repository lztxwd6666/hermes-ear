"""Speech engines. Models are loaded once; each utterance gets its own stream."""

import os
import threading
from importlib import import_module
from pathlib import Path
from typing import Any, Protocol

import numpy as np

ASR = "sherpa-onnx-streaming-paraformer-bilingual-zh-en"
TTS = "vits-melo-tts-zh_en"
SPEAKER = "3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx"


class SpeechEngine(Protocol):
    """Engines run in-process. All audio is mono signed 16-bit little-endian PCM."""

    def create_stream(self) -> Any: ...
    def transcribe(self, stream: Any, pcm: bytes, final: bool) -> str: ...
    def embedding(self, pcm: bytes) -> list[float] | None: ...
    def speak(self, text: str) -> tuple[int, bytes]: ...


def load_engine(directory: Path) -> SpeechEngine:
    adapter = os.getenv("EAR_ENGINE")
    if adapter:
        module, factory = adapter.split(":", 1)
        return getattr(import_module(module), factory)(directory)
    return Speech(directory)


class Decoder:
    def __init__(self, codec):
        self.codec = codec
        if codec == "opus":
            import av

            self.decoder = av.CodecContext.create("opus", "r")
            self.decoder.layout = "mono"
            self.resample = av.AudioResampler(format="s16", layout="mono", rate=16000)
        elif codec != "pcm":
            raise ValueError("Unsupported codec")

    def decode(self, packet):
        if self.codec == "pcm":
            if len(packet) % 2 or len(packet) > 6400:
                raise ValueError("Invalid PCM packet")
            return packet
        import av

        try:
            return b"".join(
                f.to_ndarray().tobytes()
                for frame in self.decoder.decode(av.Packet(packet))
                for f in self.resample.resample(frame)
            )
        except av.error.FFmpegError as error:
            raise ValueError("Invalid Opus packet") from error


class Speech:
    def __init__(self, directory: Path):
        import sherpa_onnx as so

        speech = directory / ASR
        self.asr = so.OnlineRecognizer.from_paraformer(
            tokens=str(speech / "tokens.txt"),
            encoder=str(speech / "encoder.int8.onnx"),
            decoder=str(speech / "decoder.int8.onnx"),
            num_threads=2,
            sample_rate=16000,
        )
        t = directory / TTS
        self.tts = so.OfflineTts(
            so.OfflineTtsConfig(
                model=so.OfflineTtsModelConfig(
                    vits=so.OfflineTtsVitsModelConfig(
                        model=str(t / "model.onnx"),
                        tokens=str(t / "tokens.txt"),
                        lexicon=str(t / "lexicon.txt"),
                        dict_dir=str(t / "dict"),
                    ),
                    num_threads=2,
                ),
                max_num_sentences=1,
            )
        )
        self.speaker = so.SpeakerEmbeddingExtractor(
            so.SpeakerEmbeddingExtractorConfig(model=str(directory / SPEAKER), num_threads=2)
        )
        self.tts_lock = threading.Lock()

    def create_stream(self):
        return self.asr.create_stream()

    def speak(self, text):
        with self.tts_lock:
            audio = self.tts.generate(text, sid=0, speed=1.08)
            return audio.sample_rate, (np.clip(audio.samples, -1, 1) * 32767).astype(
                "<i2"
            ).tobytes()

    def transcribe(self, stream, pcm, final):
        if pcm:
            stream.accept_waveform(16000, np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768)
        if final:
            stream.accept_waveform(16000, np.zeros(9600, dtype="float32"))
            stream.input_finished()
        while self.asr.is_ready(stream):
            self.asr.decode_stream(stream)
        return self.asr.get_result(stream).strip()

    def embedding(self, pcm):
        if len(pcm) < 16000:
            return None
        s = self.speaker.create_stream()
        s.accept_waveform(16000, np.frombuffer(pcm, dtype="<i2").astype("float32") / 32768)
        s.input_finished()
        if not self.speaker.is_ready(s):
            return None
        v = np.asarray(self.speaker.compute(s))
        return (v / max(float(np.linalg.norm(v)), 1e-9)).tolist()
