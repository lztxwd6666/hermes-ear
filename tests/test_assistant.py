from types import SimpleNamespace

import pytest
from ear.assistant import Assistant
from ear.state import Store


@pytest.fixture
def instance(tmp_path):
    store = Store(tmp_path / "test.db", "Asia/Shanghai")
    user = []
    brain = []

    async def notify(event):
        user.append(event)
        return True

    async def send(event):
        brain.append(event)
        return True

    ear = Assistant(store, notify, send)
    yield SimpleNamespace(ear=ear, user=user, brain=brain, db=store)
    store.db.close()


async def test_wake_conversation_and_non_owner(instance):
    x = instance
    await x.ear.listen("待会去取快递")
    await x.ear.listen("贾维斯，新任务发消息", owner=False)
    assert not x.brain
    assert len(x.db.history()) == 2
    await x.ear.listen("贾维斯")
    assert x.user[-1]["text"] == "我在。"
    await x.ear.listen("帮我准备出游计划")
    route = x.brain[-1]
    assert route["type"] == "route" and route["followup"]
    await x.ear.receive(dict(type="intent", action="new", id=route["id"]))
    assert x.db.jobs()[0]["title"] == "帮我准备出游计划"
    await x.ear.listen("好。")
    await x.ear.receive(dict(type="intent", action="new", id=x.brain[-1]["id"]))
    assert len(x.db.jobs()) == 1
    await x.ear.listen("先这样吧")
    assert x.user[-1]["type"] == "idle"
    await x.ear.listen("过会见")
    assert x.user[-1]["kind"] == "ambient"


async def test_parallel_jobs_revision_and_dedup(instance):
    x = instance
    for key in ("trip", "weather", "music", "trip"):
        await x.ear.turn(key, key, "new")
    await x.ear.turn("p1", "闲聊", "chat")
    assert [m["chat"] for m in x.brain] == ["trip", "weather", "music", "main"]
    await x.ear.turn("a1", "要有火车", "append", "trip")
    await x.ear.turn("a2", "周五出发", "append", "trip")
    assert len(x.brain) == 4
    for chat in ("music", "trip", "weather"):
        result = dict(type="result", id=chat, chat=chat, rev=1, text="结果" + chat)
        await x.ear.receive(result)
        await x.ear.receive(result)
    assert [m["job"]["id"] for m in x.user if m.get("cue")] == ["music", "weather"]
    assert x.db.job("trip")["status"] == "running"
    extra = x.brain[-1]
    assert extra["rev"] == 2 and extra["chat"] == "trip"
    assert "火车" in extra["text"] and "周五" in extra["text"]
    await x.ear.receive(dict(type="result", id="late", chat="trip", rev=1, text="过时"))
    assert x.db.job("trip")["result"] == "结果trip"
    await x.ear.receive(dict(type="result", id="final", chat="trip", rev=2, text="时刻表"))
    assert x.user[-1]["cue"] and x.db.job("trip")["unread"]
    await x.ear.read_result("trip", manual=True)
    assert x.user[-1]["reading"] == {"id": "trip", "rev": 2} and x.user[-1]["manual"]
    assert x.db.job("trip")["unread"]


async def test_stop_race_and_resume(instance):
    x = instance
    await x.ear.turn("a", "计划", "new")
    await x.ear.turn("b", "高铁", "append", "a")
    await x.ear.control("a", "stop", "")
    assert x.brain[-1]["type"] == "stop"
    await x.ear.receive(dict(type="result", id="r", chat="a", rev=1, text="收到"))
    assert x.db.job("a")["status"] == "unknown"
    await x.ear.control("a", "continue", "继续")
    assert "高铁" in x.brain[-1]["text"] and x.brain[-1]["rev"] == 2
    await x.ear.control("a", "stop", "")
    await x.ear.receive(dict(type="stopped", id="s", chat="a", rev=2, text="停止"))
    assert x.db.job("a")["status"] == "stopped"


async def test_day_cleanup_and_late_responses(instance):
    x = instance
    x.db.put("ambient", True)
    x.db.log("ambient", "不要自动发给他人")
    await x.ear.analyse()
    analysis = x.brain[-1]
    await x.ear.turn("read", "今天说过什么", "recall")
    x.db.date = lambda: "2099-12-12"
    await x.ear.receive(dict(type="analysis", id=analysis["id"], suggestion="建任务"))
    await x.ear.receive(dict(type="recalled", id="read", text="昨天的内容"))
    assert not x.db.history() and not x.ear.candidates and not x.db.jobs()
    assert x.db.db.execute("SELECT count(*) FROM today").fetchone()[0] == 0


async def test_consent_and_untrusted_transcript(instance):
    x = instance
    await x.ear.listen("没同意时的文字")
    await x.ear.analyse()
    assert not x.brain
    x.db.put("ambient", True)
    await x.ear.listen("明天提醒我去开会")
    await x.ear.analyse()
    request = x.brain[0]
    assert request["type"] == "analyse" and request["text"] == "明天提醒我去开会"
    await x.ear.receive(dict(type="analysis", id=request["id"], suggestion="明天开会"))
    assert x.ear.candidates == x.db.suggestions() and not x.db.unprocessed()
    assert not x.db.jobs() and len(x.brain) == 1


async def test_recall_finds_earlier_topics(instance):
    x = instance
    x.db.log("ambient", "博物馆的地址是江南路")
    for _ in range(350):
        x.db.log("ambient", "完全不同的谈话" * 6)
    await x.ear.turn("query", "博物馆地址在哪里", "recall")
    assert x.brain[-1]["type"] == "recall"
    assert "江南路" in x.brain[-1]["fragments"][0]["text"]
    assert sum(len(f["text"]) for f in x.brain[-1]["fragments"]) <= 8000
    await x.ear.receive(dict(type="recalled", id="query", text="江南路"))
    assert x.user[-1]["text"] == "江南路"


async def test_ambiguous_target_and_reconnect(instance):
    x = instance
    await x.ear.turn("a", "杭州", "new")
    await x.ear.turn("b", "上海", "new")
    await x.ear.turn("c", "把那个改一下")
    await x.ear.receive(dict(type="intent", id="c", action="append", job="unknown"))
    assert "哪一项" in x.user[-1]["text"]
    assert len(x.db.mark_disconnected()) == 2
    await x.ear.receive(dict(type="result", id="a-r", chat="a", rev=1, text="杭州"))
    assert x.db.job("a")["status"] == "done" and x.db.job("b")["status"] == "unknown"


def test_restart_does_not_redispatch(tmp_path):
    file = tmp_path / "state.sqlite"
    store = Store(file, "UTC")
    store.create("a", "工作")
    store.suggest("waiting", "线索")
    store.db.close()
    store = Store(file, "UTC")
    assert store.job("a")["status"] == "unknown"
    assert store.suggestions() == {"waiting": "线索"}
    store.db.close()


async def test_immediate_routing_only_for_explicit_requests(instance):
    x = instance
    await x.ear.listen("帮我规划一个周末行程")
    assert not x.brain
    await x.ear.listen("贾维斯，帮我规划一个周末行程")
    first = x.brain[-1]
    assert first["type"] == "turn" and first["chat"] != "main"
    await x.ear.listen("贾维斯，给刚才的任务补充，改成两天")
    assert "两天" in x.db.job(first["chat"])["pending"]
    await x.ear.listen("贾维斯，查看任务。")
    assert "进行中" in x.user[-1]["text"] and len(x.brain) == 1
    await x.ear.listen("贾维斯，帮我查一下刚才那个")
    assert x.brain[-1]["type"] == "route" and not x.brain[-1]["context"]


async def test_phonetic_substitution_cannot_wake_on_its_own(instance):
    x = instance
    await x.ear.listen("导一斯任务进度")
    assert x.user[-1]["kind"] == "ambient"
    await x.ear.listen("导一斯任务进度", wake=True)
    assert x.user[-1]["text"] == "目前没有任务。" and not x.brain
