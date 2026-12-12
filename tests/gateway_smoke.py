"""Run with a clean EAR_DATA + the offline fixture model only."""

import asyncio
import json
import os
import ssl
import uuid

import websockets


async def smoke():
    tls = ssl.create_default_context(cafile=os.environ["TEST_CA"]) if os.getenv("TEST_CA") else None
    async with websockets.connect(
        os.getenv("TEST_URL", "ws://127.0.0.1:18090/ear"),
        ssl=tls,
        additional_headers={"Authorization": "Bearer " + os.environ["EAR_DEVICE_KEY"]},
        proxy=None,
    ) as ws:

        async def recv():
            m = json.loads(await asyncio.wait_for(ws.recv(), 60))
            print(
                m["type"],
                m.get("kind", ""),
                m.get("job", {}).get("status", ""),
                m.get("text", "")[:60],
                flush=True,
            )
            return m

        hello = await recv()
        if not hello["online"]:
            while (await recv())["type"] != "gateway":
                pass
        ids = set()
        append_target = None
        for text, mode in (
            ("查询杭州天气", "new"),
            ("研究音乐", "new"),
            ("准备行程", "new"),
            ("今天有什么好听的音乐", "auto"),
        ):
            uid = uuid.uuid4().hex
            if mode == "new":
                ids.add(uid)
                if append_target is None:
                    append_target = uid
            await ws.send(json.dumps(dict(type="turn", mode=mode, text=text, id=uid)))
        await ws.send(
            json.dumps(
                dict(
                    type="turn",
                    id=uuid.uuid4().hex,
                    mode="append",
                    job=append_target,
                    text="EAR_APPEND_CHECK",
                )
            )
        )
        chat = False
        while ids or not chat:
            m = await recv()
            if m["type"] == "line" and "测试通过" in m["text"]:
                chat = True
            if m["type"] == "task" and m["job"]["status"] == "done":
                if m["job"]["id"] == append_target:
                    assert m["job"]["rev"] == 2 and "追加成功" in m["job"]["result"]
                else:
                    assert "测试通过" in m["job"]["result"]
                ids.discard(m["job"]["id"])
        print("Hermes gateway: chat + 3 distinct jobs + revision 2 OK")
        for allow in (False, True):
            uid = uuid.uuid4().hex
            await ws.send(
                json.dumps(dict(type="turn", mode="new", text="EAR_APPROVAL_TEST", id=uid))
            )
            prompted = False
            while True:
                m = await recv()
                if m["type"] == "approval":
                    assert "read_file" in m["text"]
                    prompted = True
                    await ws.send(json.dumps(dict(type="approval", id=m["id"], allow=allow)))
                if m["type"] == "task" and m["job"]["id"] == uid and m["job"]["status"] == "done":
                    assert prompted
                    assert ("已允许" if allow else "已拒绝") in m["job"]["result"]
                    break
        print("Hermes gateway: phone deny + approve once OK")


if __name__ == "__main__":
    asyncio.run(smoke())
