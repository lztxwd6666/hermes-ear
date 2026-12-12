"""One process, one paired phone, one platform adapter. No recording files."""

import asyncio
import base64
import hmac
import json
import os
import re
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from .assistant import WAKE, Assistant
from .audio import Decoder, SpeechEngine, load_engine
from .state import Store


class Channel:
    def __init__(self):
        self.ws = None
        self.lock = asyncio.Lock()

    async def send(self, msg):
        async with self.lock:
            sock = self.ws
            if sock is not None:
                try:
                    await asyncio.wait_for(sock.send_json(msg), 4)
                    return True
                except (TimeoutError, RuntimeError, OSError, WebSocketDisconnect):
                    if self.ws is sock:
                        self.ws = None
        return False

    async def attach(self, ws, secret):
        expected = "Bearer " + secret
        if not hmac.compare_digest(ws.headers.get("authorization", "").encode(), expected.encode()):
            await ws.close(code=1008)
            return False
        await ws.accept()
        old, self.ws = self.ws, ws
        if old:
            with suppress(RuntimeError, OSError, WebSocketDisconnect):
                await old.close(4001)
        return True


class Microphone:
    def __init__(self, ear, engine):
        self.ear = ear
        self.engine = engine
        self.stream = None
        self.enroll = False
        self.decoder = None
        self.pcm = bytearray()

    def discard(self):
        self.stream = None
        self.pcm.clear()
        self.decoder = None
        self.enroll = False
        self.ear.pause()

    def begin(self, msg):
        if not self.engine:
            raise ValueError("语音引擎未启用")
        if self.decoder is None or self.decoder.codec != msg["codec"]:
            self.decoder = Decoder(msg["codec"])
        self.ear.listening = True
        self.ear.last_audio = time.monotonic()
        self.wake = msg.get("wake") is True
        self.keyword_offset = 0
        self.pcm = bytearray()
        self.cursor = 0
        self.stream = self.engine.create_stream()

    def detected(self, last_token_ms):
        if self.stream is None:
            return
        self.wake = True
        # Timestamp of the final pinyin token, relative to the start of this utterance.
        if 0 < last_token_ms <= len(self.pcm) // 32 + 100:
            self.keyword_offset = (last_token_ms + 80) * 32

    async def push(self, b=b"", end=False):
        if not self.stream:
            return
        if b:
            self.ear.last_audio = time.monotonic()
            self.pcm.extend(self.decoder.decode(b))
        if len(self.pcm) > 32000 * 35:
            self.discard()
            raise ValueError("单次语音过长，请分段")
        if not end and len(self.pcm) - self.cursor < 10240:
            return
        text = await asyncio.to_thread(
            self.engine.transcribe, self.stream, bytes(self.pcm[self.cursor :]), end
        )
        self.cursor = len(self.pcm)
        if not end:
            if text:
                await self.ear.notify(dict(type="partial", text=text))
            return
        self.stream = None
        await self.ear.notify(dict(type="partial", text=""))
        saved = self.ear.db.get("speaker")
        owner = True
        if self.enroll or saved:
            embedding = await asyncio.to_thread(self.engine.embedding, bytes(self.pcm))
            if self.enroll:
                self.enroll = False
                self.pcm.clear()
                if embedding is None or self.cursor < 64000:
                    raise ValueError("录入太短，请重新录入至少 2 秒的自然语音")
                self.ear.db.put("speaker", embedding)
                await self.ear.notify(dict(type="voiceprint", enabled=True))
                return
            owner = embedding is not None and float(np.dot(saved, embedding)) >= float(
                os.getenv("EAR_SPEAKER_THRESHOLD", "0.38")
            )
        if owner and self.keyword_offset and not WAKE.match(text):
            # Keep the full waveform for speaker verification. Only re-decode if
            # the streaming ASR failed to recognize a locally verified keyword.
            suffix = bytes(self.pcm[self.keyword_offset :])
            text = (
                await asyncio.to_thread(
                    self.engine.transcribe, self.engine.create_stream(), suffix, True
                )
                if suffix
                else ""
            )
        self.pcm.clear()
        if text or self.wake:
            await self.ear.listen(text or "贾维斯", wake=self.wake, owner=owner)


def create_app(*, engine: SpeechEngine | None = None, state_dir=None, text_only=False):
    phone, bridge = Channel(), Channel()
    mobile_key = os.environ["EAR_DEVICE_KEY"]
    bridge_key = os.environ["EAR_BRIDGE_KEY"]
    if min(len(mobile_key), len(bridge_key)) < 32 or mobile_key == bridge_key:
        raise ValueError("Configure distinct device and bridge keys (>=32 characters)")
    db = Store(
        Path(state_dir or os.getenv("EAR_DATA", "runtime")) / "ear.sqlite",
        os.getenv("EAR_TIMEZONE", "Asia/Shanghai"),
    )
    ear = Assistant(db, phone.send, bridge.send)
    speech = engine

    async def monitor():
        next_analysis = time.monotonic() + 60
        day = ear.day
        while True:
            await asyncio.sleep(1)
            ear.tick()
            if ear.day != day:
                day = ear.day
                await phone.send(dict(type="reset"))
            await ear.expire()
            if time.monotonic() >= next_analysis:
                next_analysis = time.monotonic() + 60
                if bridge.ws and db.get("ambient") is True:
                    await ear.analyse()

    @asynccontextmanager
    async def lifespan(app):
        nonlocal speech
        if speech is None and not text_only:
            speech = await asyncio.to_thread(load_engine, Path(os.getenv("EAR_MODELS", ".models")))
        task = asyncio.create_task(monitor())
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            db.db.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.ear = ear

    @app.get("/health")
    async def health():
        return {
            "ok": True,
            "speech": speech is not None,
            "hermes": bridge.ws is not None,
        }

    @app.websocket("/bridge")
    async def gateway(ws: WebSocket):
        if not await bridge.attach(ws, bridge_key):
            return
        await phone.send(dict(type="gateway", online=True))
        try:
            while bridge.ws is ws:
                message = await ws.receive_json()
                if bridge.ws is not ws:
                    break
                await ear.receive(message)
                await bridge.send(dict(type="received", id=message.get("id")))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            if bridge.ws is ws:
                bridge.ws = None
                await phone.send(dict(type="gateway", online=False))
            if bridge.ws is None:
                for job in db.mark_disconnected():
                    await ear.update(job)
                for key in list(ear.approvals):
                    ear.approvals.pop(key, None)
                    await phone.send(dict(type="closed", id=key))

    @app.websocket("/ear")
    async def mobile(ws: WebSocket):
        if not await phone.attach(ws, mobile_key):
            return
        ear.pause()
        ear.tick()
        mic = Microphone(ear, speech)
        await phone.send(
            dict(
                type="hello",
                version=1,
                online=bridge.ws is not None,
                voiceprint=bool(db.get("speaker")),
                ambient=db.get("ambient") is True,
                history=db.history(),
                jobs=db.jobs(),
                approvals=list(ear.approvals.values()),
                proposals=ear.candidates,
            )
        )
        playing = None

        async def speak(text, nonce):
            ok = False
            try:
                if not speech:
                    return
                summary = text if len(text) <= 320 else text[:300] + "。完整内容请在手机上查看。"
                for part in re.findall(r".{1,75}(?:[，。！？\n]|$)|.{1,75}", summary):
                    if phone.ws is not ws:
                        return
                    rate, audio = await asyncio.to_thread(speech.speak, part)
                    if not audio:
                        continue
                    if phone.ws is ws:
                        ok = await phone.send(
                            dict(
                                type="audio",
                                rate=rate,
                                id=nonce,
                                pcm=base64.b64encode(audio).decode(),
                            )
                        )
                        if not ok:
                            return
            except Exception:
                ok = False
            finally:
                if phone.ws is ws:
                    await phone.send(dict(type="audio_end", id=nonce, ok=ok))

        async def command(m):
            nonlocal playing
            ear.tick()
            op = m["type"]
            if op == "begin":
                mic.begin(m)
            elif op == "wake":
                mic.detected(int(m.get("lastTokenMs", 0)))
            elif op == "end":
                await mic.push(end=True)
            elif op in ("discard", "interrupt"):
                if playing:
                    playing.cancel()
                if op == "discard":
                    mic.discard()
            elif op == "speak":
                if playing:
                    playing.cancel()
                playing = asyncio.create_task(speak(m["text"], m["id"]))
            elif op == "consent":
                if m["enabled"] is not True:
                    ear.analysis = None
                    ear.proactive = None
                    db.analysed(2**63 - 1)
                db.put("ambient", m["enabled"] is True)
                await phone.send(dict(type="consent", enabled=db.get("ambient")))
            elif op == "enroll":
                if mic.stream:
                    raise ValueError("等这句话说完再录入声纹")
                mic.enroll = True
            elif op == "forget":
                mic.enroll = False
                db.put("speaker", None)
                await phone.send(dict(type="voiceprint", enabled=False))
            elif op == "clear":
                db.clear()
                ear.reset_day()
                mic.discard()
                await phone.send(dict(type="reset"))
            elif op == "history":
                await phone.send(dict(type="history", history=db.history(int(m["before"]))))
            elif op == "read":
                await ear.read_result(m.get("job"), manual=True)
            elif op == "heard":
                job = db.job(m["job"])
                if job and job["rev"] == m["rev"]:
                    await ear.update(db.change(job["id"], unread=0))
            elif op == "played":
                if ear.listening:
                    ear.active_until = time.monotonic() + 10
            elif op == "approval":
                req = ear.approvals.get(m["id"])
                if not req or req["expires"] <= time.time():
                    raise ValueError("确认已过期")
                if not await bridge.send(
                    dict(type="decision", id=req["id"], allow=m["allow"] is True)
                ):
                    raise ValueError("Hermes 未连接，确认未送达")
            elif op == "proposal":
                title = ear.candidates.get(m["id"])
                if title and m["accept"] is True:
                    if not bridge.ws:
                        raise ValueError("Hermes 暂未连接")
                    job = m.get("job")
                    if job and not db.job(job):
                        raise ValueError("任务不存在")
                    if job and db.job(job)["status"] in ("unknown", "stopping"):
                        raise ValueError("请先核对该任务进度")
                    await ear.turn(m["id"], title, "append" if job else "new", job)
                if title:
                    ear.candidates.pop(m["id"], None)
                    db.suggest(m["id"], None)
                    await phone.send(dict(type="resolved", id=m["id"]))
            elif op == "turn":
                ident = m["id"]
                if not re.fullmatch("[a-zA-Z0-9-]{8,64}", ident) or ident in (
                    "main",
                    "notice",
                ):
                    raise ValueError("无效消息编号")
                await ear.turn(ident, m["text"][:4096], m.get("mode", "auto"), m.get("job"))
                await phone.send(dict(type="ack", id=ident))
            else:
                raise ValueError("未知指令")

        try:
            while phone.ws is ws:
                packet = await ws.receive()
                if packet["type"] == "websocket.disconnect" or phone.ws is not ws:
                    break
                try:
                    if packet.get("bytes") is not None:
                        await mic.push(packet["bytes"])
                    else:
                        await command(json.loads(packet["text"]))
                except ValueError as error:
                    if packet.get("bytes") is not None:
                        mic.discard()
                    detail = (
                        str(error)
                        if str(error)[:1] and str(error)[0] >= "一"
                        else "语音或请求格式无效，请重试。"
                    )
                    await phone.send(dict(type="error", text=detail))
                except (KeyError, TypeError, AttributeError, OverflowError):
                    await phone.send(dict(type="error", text="请求无效或已过期，请重新操作。"))
        finally:
            if playing:
                playing.cancel()
            if phone.ws is ws:
                mic.discard()
                phone.ws = None

    return app
