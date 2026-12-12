"""One private assistant. Only explicitly addressed turns can dispatch tools."""

import re
import time
from uuid import uuid4

from .state import Store

STOP = {"暂停", "先停一下", "停止任务", "取消这个任务", "别做了"}
HEAR = {"讲", "讲吧", "说吧", "念一下", "播报结果", "讲一下", "说", "播报"}
ENDING = {"再见", "先这样", "先这样吧", "你去忙吧", "退下", "结束对话"}
DELEGATE = re.compile(
    r"^(?:麻烦|请)?你?(?:帮我|替我)(?:查|订|预订|准备|规划|整理|拟|起草|安排|找|搜索|调研|比较|写|做)"
)
WAKE = re.compile(
    r"^[，。！？、,!?\s]*(?:嘿|你好|嗨)?[，、,\s]*(?:贾维斯|贾维丝|假维斯|贾维思|jarvis|赫尔墨斯|hermes)[。！？、,，!?\s]*",
    re.I,
)
# Only trim these ASR substitutions when the phone already detected the keyword.
# They must never turn an ordinary ambient segment into an explicit instruction.
DETECTED_WAKE = re.compile(
    r"^(?:你好|嘿|嗨)?[，、, ]*(?:导一斯|[加假贾嘉甲][一维威为伟][斯思丝])[，。、！, ]*"
)


class Assistant:
    def __init__(self, store: Store, notify, send):
        self.db, self.notify, self.send = store, notify, send
        self.active_until = 0
        self.analysis = None
        self.routes = {}
        self.approvals = {}
        self.candidates = store.suggestions()
        self.recalls = {}
        self.proactive = None
        self.last_audio = 0
        self.last_prompt = 0
        self.listening = False
        self.focus = None
        self.stopping = {}
        self.day = store.date()

    def reset_day(self):
        self.day = self.db.date()
        self.analysis = None
        self.proactive = None
        self.candidates.clear()
        self.routes.clear()
        self.recalls.clear()
        self.active_until = 0

    def pause(self):
        self.active_until = 0
        self.listening = False
        self.proactive = None
        self.routes = {k: v for k, v in self.routes.items() if not v[1]}

    def tick(self):
        self.db.purge()
        if self.db.date() != self.day:
            self.reset_day()

    async def log(self, kind, text, **extra):
        await self.notify(dict(type="line", **self.db.log(kind, text), **extra))

    async def say(self, text, **extra):
        self.active_until = time.monotonic() + 10
        await self.log("assistant", text, speak=True, **extra)

    async def update(self, job, cue=False):
        await self.notify(dict(type="task", job=job, cue=cue))

    async def analyse(self):
        self.tick()
        if not self.db.get("ambient"):
            return
        if self.analysis and time.monotonic() < self.analysis[2]:
            return
        rows = self.db.unprocessed()
        if not rows:
            return
        ident = uuid4().hex
        self.analysis = (ident, rows[-1]["seq"], time.monotonic() + 55)
        if not await self.send(
            dict(
                type="analyse",
                id=ident,
                text="\n".join(x["text"] for x in rows),
                jobs=self.context(),
            )
        ):
            self.analysis = None

    def context(self):
        return [
            dict(id=j["id"], title=j["title"][:150], status=j["status"])
            for j in self.db.jobs()[:12]
        ]

    async def listen(self, text, *, wake=False, owner=True):
        self.tick()
        self.last_audio = time.monotonic()
        text = text.strip()
        if not text:
            return
        match = WAKE.match(text)
        if not match and wake:
            match = DETECTED_WAKE.match(text)
        explicit = owner and (wake or bool(match))
        if match and explicit:
            text = text[match.end() :].strip()
        simple = text.strip(" ，。?？!！")
        if owner and simple in HEAR and any(j["unread"] for j in self.db.jobs()):
            await self.read_result()
        elif explicit and not text:
            await self.say("我在。")
        elif (explicit or (owner and time.monotonic() < self.active_until)) and simple in ENDING:
            self.active_until = 0
            await self.notify({"type": "idle"})
        elif explicit:
            await self.turn(uuid4().hex, text)
        elif owner and time.monotonic() < self.active_until:
            # Follow-ups are classified in an isolated, tool-free call first.
            await self.route(uuid4().hex, text, True)
        else:
            await self.log("ambient", text)

    async def read_result(self, ident=None, manual=False):
        jobs = [j for j in self.db.jobs() if (j["id"] == ident if ident else j["unread"])]
        if not jobs:
            return await self.say("目前没有待播报的结果。")
        j = jobs[0]
        if not j["result"]:
            return await self.say("这项任务还没有结果。")
        # Mark as read only after the phone finishes playing this specific revision.
        await self.say(j["result"], manual=manual, reading=dict(id=j["id"], rev=j["rev"]))

    async def turn(self, ident, text, mode="auto", job=None):
        self.tick()
        text = text.strip()
        if not text:
            return
        if not self.db.claim("user:" + ident):
            return
        await self.log("user", text)
        self.active_until = time.monotonic() + 10
        if mode == "auto":
            simple = text.strip(" ，。?？!！")
            if simple in HEAR:
                return await self.read_result()
            if simple in STOP and self.focus:
                return await self.control(self.focus, "stop", "")
            if simple in {"继续刚才的任务", "继续上个任务"} and self.focus:
                return await self.control(self.focus, "continue", text)
            if (
                text.startswith(("给刚才的任务补充", "补充刚才的任务", "给上个任务补充"))
                and self.focus
            ):
                mode = "append"
                job = self.focus
            elif text.startswith(("后台任务", "新任务", "另一个任务")) or (
                DELEGATE.match(text)
                and not re.search(r"刚才|之前|上个|上一|这项|那项|补充|取消|停止", text)
            ):
                mode = "new"
            elif text.startswith(("回顾今天", "回顾一下今天", "今天的谈话里")):
                mode = "recall"
            elif simple in ("列出任务", "查看任务", "任务进度", "现在有哪些任务"):
                return await self.status()
            elif simple in {
                "你好",
                "在吗",
                "你在吗",
                "谢谢",
                "早上好",
                "晚上好",
                "你是谁",
            } or text.startswith(("聊聊", "我们聊聊", "陪我聊", "请解释")):
                mode = "chat"
            else:
                return await self.route(ident, text, False)
        await self.dispatch(ident, text, mode, job)

    async def route(self, ident, text, followup):
        if len(self.routes) >= 12:
            return await self.say("还有几条消息在处理，请稍后再试。")
        self.routes[ident] = (text, followup, time.monotonic() + 20)
        history = []
        if followup:
            history = [
                dict(role=x["kind"], text=x["text"][:140])
                for x in self.db.history(limit=12)
                if x["kind"] in ("user", "assistant")
            ]
        if not await self.send(
            dict(
                type="route",
                id=ident,
                text=text,
                followup=followup,
                focus=self.focus,
                jobs=self.context(),
                context=history[-3:],
            )
        ):
            self.routes.pop(ident, None)
            if followup:
                await self.log("ambient", text)
            else:
                await self.say("Hermes 暂未连接，这条指令没有执行。")

    async def status(self):
        labels = {
            "running": "进行中",
            "done": "已完成",
            "stopping": "正在停止",
            "stopped": "已停止",
            "unknown": "待核对",
            "failed": "失败",
        }
        await self.say(
            "。".join(
                f"{j['title'][:30]}，{labels.get(j['status'], '待核对')}" for j in self.context()
            )
            or "目前没有任务。"
        )

    async def dispatch(self, ident, text, action, job):
        if action == "status":
            return await self.status()
        if action == "new":
            task = self.db.create(ident, text)
            self.focus = ident
            await self.run(task, text)
        elif action in ("stop", "append", "continue"):
            await self.control(job, action, text)
        elif action in ("chat", "recall"):
            # Background text is returned as data only to an isolated completion.
            if action == "recall":
                fragments = self.db.recall(text)
                if not fragments:
                    return await self.say("今天还没有环境转写。")
                self.recalls[ident] = time.monotonic() + 60
                packet = dict(type="recall", id=ident, text=text, fragments=fragments)
            else:
                packet = dict(type="turn", id=ident, chat="main", rev=0, text=text)
            if not await self.send(packet):
                self.recalls.pop(ident, None)
                await self.say("Hermes 暂未连接，这条消息没有发出。")
        else:
            await self.say("请告诉我，你想让我做哪件事？")

    async def run(self, task, text):
        await self.update(task)
        if await self.send(
            dict(type="turn", chat=task["id"], rev=task["rev"], text=text, id=uuid4().hex)
        ):
            await self.say("已经交给后台处理。")
        else:
            await self.update(
                self.db.change(task["id"], status="failed", result="没有连接到 Hermes。")
            )
            await self.say("没有连接到 Hermes，任务未发出。")

    async def control(self, ident, action, text):
        task = self.db.job(ident)
        if not task:
            return await self.say("你指的是哪一项任务？")
        self.focus = ident
        if action == "stop":
            if task["status"] not in ("running", "unknown"):
                return await self.say("这项任务当前没有在执行。")
            await self.update(self.db.change(ident, status="stopping"))
            self.stopping[ident] = time.monotonic() + 30
            sent = await self.send(dict(type="stop", chat=ident, id=uuid4().hex, rev=task["rev"]))
            if not sent:
                await self.update(self.db.change(ident, status="unknown"))
            return await self.say(
                "已请求停止，正在核实进度。" if sent else "连接中断，停止请求未送达。"
            )
        if task["status"] == "stopping":
            return await self.say("等后台确认停止后再继续。")
        if task["status"] == "unknown" and action != "continue":
            return await self.say("上次执行状态需要核对，请先确认是否继续。")
        if task["status"] == "running":
            pending = (task["pending"] + "\n" + text).strip()
            await self.update(self.db.change(ident, pending=pending))
            return await self.say("已记下补充，当前步骤结束后会继续处理。")
        follow = (
            "用户主动要求继续。先核对上次已完成的操作，不要重复提交。\n" + text
            if action == "continue"
            else text
        )
        follow = f"原任务：{task['title']}\n未处理的补充：{task['pending']}\n{follow}"
        await self.run(
            self.db.change(ident, rev=task["rev"] + 1, status="running", unread=0, pending=""),
            follow,
        )

    async def expire(self):
        clock = time.monotonic()
        for key, deadline in list(self.stopping.items()):
            if clock > deadline:
                self.stopping.pop(key, None)
                job = self.db.job(key)
                if job and job["status"] == "stopping":
                    await self.update(
                        self.db.change(
                            key,
                            status="unknown",
                            unread=1,
                            result=job["result"] or "还没有收到停止回执，请核实后台进度。",
                        ),
                        True,
                    )
        for key, deadline in list(self.recalls.items()):
            if clock > deadline:
                self.recalls.pop(key, None)
                await self.say("回顾超时了，请稍后再试。")
        if (
            self.proactive
            and self.listening
            and self.db.get("ambient")
            and clock > max(self.last_audio + 5, self.active_until, self.last_prompt + 300)
        ):
            key, self.proactive = self.proactive, None
            if key in self.candidates:
                self.last_prompt = clock
                await self.notify(
                    dict(type="hint", text="有一条新的谈话线索，想处理时请在任务里确认。")
                )
        for key, (text, followup, deadline) in list(self.routes.items()):
            if time.monotonic() > deadline:
                self.routes.pop(key, None)
                if followup:
                    await self.log("ambient", text)
                else:
                    await self.say("无法确定这句话的意图，请重试或手动新建任务。")
        for key, req in list(self.approvals.items()):
            if req["expires"] <= time.time():
                self.approvals.pop(key, None)
                await self.notify(dict(type="closed", id=key))

    async def receive(self, msg):
        self.tick()
        kind = msg["type"]
        ident = msg.get("id")
        if kind == "recalled":
            if self.recalls.pop(ident, None):
                await self.say(msg["text"])
        elif kind == "analysis":
            if not self.db.get("ambient") or not self.analysis or self.analysis[0] != ident:
                return
            self.db.analysed(self.analysis[1])
            self.analysis = None
            suggestion = msg.get("suggestion", "").strip()[:250]
            if suggestion and suggestion not in self.candidates.values():
                self.candidates[ident] = suggestion
                self.db.suggest(ident, suggestion)
                self.proactive = ident
                await self.log("suggestion", suggestion, proposal=ident)
        elif kind == "intent":
            data = self.routes.pop(ident, None)
            if data is None:
                return
            text, followup, _ = data
            action = msg["action"]
            if followup and (
                action == "ambient"
                or text.strip("。！？ ") in {"好", "好的", "行", "嗯", "可以", "对", "是"}
            ):
                return await self.log("ambient", text)
            if followup:
                await self.log("user", text)
            if action == "clarify":
                return await self.say(msg.get("question") or "刚才是在跟我说话吗？")
            await self.dispatch(ident, text, action, msg.get("job"))
        elif kind == "approval":
            self.approvals[ident] = msg
            await self.notify(msg)
        elif kind == "closed":
            self.approvals.pop(ident, None)
            await self.notify(msg)
        elif kind == "analyser_error":
            if not self.analysis or self.analysis[0] != ident:
                return
            self.analysis = None
            await self.notify(dict(type="error", text="环境摘要暂时不可用，稍后重试。"))
        elif kind in ("result", "stopped", "failure"):
            if not ident or not self.db.claim("event:" + ident):
                return
            text = msg.get("text", "").strip()
            chat = msg.get("chat", "main")
            if chat == "main":
                return await self.say(text)
            if chat == "notice":
                self.db.create(ident, text[:45])
                await self.update(self.db.change(ident, result=text, status="done", unread=1), True)
                return
            job = self.db.job(chat)
            if (
                not job
                or job["rev"] != msg.get("rev")
                or job["status"] not in ("unknown", "running", "stopping")
            ):
                return
            if kind == "result" and job["pending"] and job["status"] == "running":
                more = job["pending"]
                return await self.run(
                    self.db.change(chat, rev=job["rev"] + 1, pending="", result=text),
                    "补充原任务要求，结合已有成果处理并重新核对，不重复执行外部操作。\n" + more,
                )
            state = {"result": "done", "failure": "failed", "stopped": "stopped"}[kind]
            self.stopping.pop(chat, None)
            if job["status"] == "stopping" and kind != "stopped":
                state = "unknown"
            await self.update(self.db.change(chat, status=state, result=text, unread=1), True)
