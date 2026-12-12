"""Loopback-only compatible model used to exercise the real Hermes gateway."""

import json
import time

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

app = FastAPI()


@app.get("/v1/models")
def models():
    return {
        "object": "list",
        "data": [{"id": "ear-fixture", "object": "model", "context_length": 65536}],
    }


@app.post("/v1/chat/completions")
async def complete(body: dict):
    words = json.dumps(body["messages"], ensure_ascii=False)
    text = "测试通过，已收到请求。"
    if "分流" in words:
        text = json.dumps({"action": "chat", "job": "", "question": ""})
    elif "寻找提醒" in words or "suggestion" in words:
        text = json.dumps({"suggestion": "下班取快递"})
    response = dict(id="chatcmpl-fixture", model="ear-fixture", created=int(time.time()))
    answer = {"role": "assistant", "content": text}
    finish = "stop"
    last = body["messages"][-1]
    if last["role"] == "tool" and "EAR_APPROVAL_TEST" in words:
        answer["content"] = "已拒绝" if "BLOCKED" in str(last.get("content")) else "已允许"
    if "EAR_APPEND_CHECK" in str(last.get("content")) and last["role"] == "user":
        answer["content"] = "追加成功"
    if (
        "EAR_APPROVAL_TEST" in str(last.get("content"))
        and last["role"] == "user"
        and body.get("tools")
    ):
        call = dict(
            id="call_test",
            type="function",
            function={
                "name": "read_file",
                "arguments": json.dumps({"path": "/etc/os-release", "limit": 1}),
            },
        )
        if body.get("stream"):
            call["index"] = 0
        answer = dict(role="assistant", content=None, tool_calls=[call])
        finish = "tool_calls"
    if body.get("stream"):

        async def parts():
            for delta, reason in ((answer, None), ({}, finish)):
                item = dict(
                    **response,
                    object="chat.completion.chunk",
                    choices=[dict(index=0, delta=delta, finish_reason=reason)],
                )
                yield "data: " + json.dumps(item) + "\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(parts(), media_type="text/event-stream")
    return dict(
        **response,
        object="chat.completion",
        choices=[dict(index=0, message=answer, finish_reason=finish)],
        usage=dict(prompt_tokens=5, completion_tokens=5, total_tokens=10),
    )
