"""The studio as a team of agents (設計稿「製作後台改版 · 管理智能體團隊」).

Every piece of automated work on Midea is an *agent* with a name, a job, a schedule, an autonomy level, tools and
hand-offs. This module is the hub the console reads:

- **registry**   the eight built-in agents (+ extra research agents an admin creates) and their settings
                 (`agent_config`: paused, autonomy, schedule, instructions).
- **runs**       `agent_run` rows with live steps (`with hub.run("news", "每日報導") as r: r.step(...)`), so the
                 console can show each execution as a trace; `agent_state` for "blocked" with a reason;
                 `agent_count` for per-day counters of always-on agents (moderation, replies).
- **status**     one of 工作中 · 完成 · 待命 · 等你決定 · 受阻 · 暫停, derived from runs, state and the inbox.
- **inbox**      everything waiting on a person: production gates, report drafts, open reviews, blocked agents —
                 each with the agent's own checks and suggested action.
- **resources**  the GPU as Midea sees it, including processes Midea did not start (never stopped by Midea),
                 sampled every minute for the day's timeline.
"""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any, Iterator

from ..config import settings
from ..log import get_logger
from .programming import now_local
from .store import Store

log = get_logger("site.agents")

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_config (key TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS agent_run (
  id INTEGER PRIMARY KEY, agent TEXT NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL, started REAL NOT NULL,
  finished REAL, summary TEXT, steps TEXT NOT NULL DEFAULT '[]', current TEXT
);
CREATE INDEX IF NOT EXISTS agent_run_a ON agent_run(agent, started);
CREATE TABLE IF NOT EXISTS agent_state (agent TEXT PRIMARY KEY, state TEXT NOT NULL, reason TEXT, since REAL NOT NULL);
CREATE TABLE IF NOT EXISTS agent_count (agent TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, n INTEGER NOT NULL,
  PRIMARY KEY (agent, day, kind));
CREATE TABLE IF NOT EXISTS agent_event (id INTEGER PRIMARY KEY, agent TEXT NOT NULL, level TEXT NOT NULL, message TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS agent_event_a ON agent_event(agent, at);
CREATE TABLE IF NOT EXISTS agent_hold (item TEXT PRIMARY KEY, by TEXT, note TEXT, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS gpu_sample (at REAL PRIMARY KEY, total_gb REAL, used_gb REAL, foreign_gb REAL, procs TEXT);
"""

AUTONOMY = {"propose": "只提案", "approve": "做完先給你看", "publish": "發布後可撤回"}
# 沒有人反對就繼續：關卡與草稿等 `minutes` 分鐘，管理者沒有退回、取消或「暫緩」就自動核准，工作不因為沒人上線而停下。
POLICY = {"auto": True, "minutes": 60}
POLICY_MINUTES = (15, 30, 60, 120, 240, 480)
STATES = {"work": "工作中", "done": "完成", "idle": "待命", "wait": "等你決定", "block": "受阻", "paused": "暫停"}
NEWS_PIPELINES = {"animated-explainer", "motion-graphics", "documentary-montage", "hybrid"}

# key: (name, role, icon, kind, schedule label, default autonomy, tools, gpu, hand-offs, pausable)
BUILTIN: dict[str, dict] = {
    "news": dict(name="晨報記者", role="每天寫 5 篇深度報導（新聞、GitHub、論文）", icon="news", type="news",
                 autonomy="publish", tools=["RSS", "Hacker News", "GitHub API", "arXiv", "網頁讀取", "Qwen"], gpu="Qwen 24 GB",
                 handoff=["美術（封面）", "讀者"], pausable=True, assign=True,
                 rules=["每天 5 篇；至少 1 GitHub、1 論文", "每篇先定敘事框架：寫給誰、回答什麼、讀完可以做什麼，每節一個重點", "寫完逐段審稿並校正簡體字、金額、重複句；沒過就送你看過", "圖的數字必須出自來源；同一張圖不混用單位", "深度分析 ≥ 1,500 字",
                        "14 天內不重寫同一來源", "想看續作 ≥ 20 → 隔天寫續作"]),
    "research": dict(name="研究員", role="每週寫一份 5,000–8,000 字的專題研究", icon="paper", type="research",
                     autonomy="approve", tools=["網頁讀取", "Hacker News", "arXiv", "Qwen"], gpu="Qwen 24 GB",
                     handoff=["你（發布前看過）"], pausable=True, assign=True,
                     rules=["每週從本週報導找一個反覆出現的主題", "至少讀 12 個來源", "6 節以上、≥ 4,000 字，每個論點附引用"]),
    "art": dict(name="美術", role="畫文章封面（Z-Image-Turbo）", icon="brush", type="art", autonomy="publish",
                tools=["圖片生成"], gpu="Z-Image 22 GB", handoff=["讀者"], pausable=True,
                rules=["不畫真人、不放文字與商標", "封面沒畫成每 30 分鐘再試，只補最近 7 天"]),
    "producer": dict(name="製片", role="依製作管線把企劃做成影片", icon="film", type="producer", autonomy="approve",
                     tools=["13 條製作管線", "H3 影片", "VoxCPM", "ACE-Step"], gpu="H3 40 GB 等", handoff=["你（關卡）", "節目編排"],
                     pausable=False, assign=True, rules=["每個關卡先給你看；沒有人反對就照「需要你」的等待時間繼續", "品質檢查未過的成片不會自動上架", "新聞解說片用 animated-explainer"]),
    "picker": dict(name="選片編輯", role="每週一選兩篇報導做成影片：編輯選、觀眾選", icon="star", type="picker",
                   autonomy="publish", tools=["Qwen", "讀者反饋"], gpu="Qwen 24 GB", handoff=["製片"], pausable=True,
                   rules=["觀眾選：做成影片 ×3 + 想看續作 ×2 + 問題 +1 + 有幫助 ×0.5 + 讀完 / 100", "匿名反應最多 30%"]),
    "mod": dict(name="編審", role="審核聊天、許願、提問，處理檢舉", icon="shield", type="mod", autonomy="publish",
                tools=["規則", "Qwen"], gpu="Qwen 24 GB", handoff=["你（檢舉）"], pausable=True,
                rules=["規則先擋，AI 每 30 秒複查", "3 人檢舉先隱藏，違規處置等你"]),
    "prog": dict(name="節目編排", role="排官方頻道節目表、歸納主題、觀眾投票", icon="calendar", type="prog",
                 autonomy="publish", tools=["節目表", "主題歸納"], gpu="—", handoff=["讀者"], pausable=False,
                 rules=["每 6 小時歸納主題", "每週一 09:00 公布下週節目表"]),
    "cast": dict(name="演員經紀", role="以演員口吻回覆觀眾提問", icon="mask", type="cast", autonomy="publish",
                 tools=["演員設定", "Qwen"], gpu="Qwen 24 GB", handoff=["讀者"], pausable=True,
                 rules=["≤ 80 字、第一人稱", "只有提問者看得到", "不談真人、政治、醫療投資法律"]),
}
ORDER = ["news", "research", "art", "producer", "picker", "mod", "prog", "cast"]

HUB: "AgentHub | None" = None


def hub() -> "AgentHub | None":
    return HUB


def count(agent: str, kind: str, n: int = 1) -> None:
    if HUB:
        HUB.count(agent, kind, n)


def event(agent: str, message: str, level: str = "info") -> None:
    if HUB:
        HUB.event(agent, message, level)


def set_state(agent: str, state: str | None, reason: str = "") -> None:
    if HUB:
        HUB.set_state(agent, state, reason)


@contextmanager
def run(agent: str, title: str) -> Iterator["Run"]:
    if not HUB:
        yield Run(None, 0)
        return
    with HUB.run(agent, title) as r:
        yield r


class Run:
    """A live execution: steps are written as they happen so the console can follow along."""

    def __init__(self, hub_: "AgentHub | None", rid: int):
        self.h, self.id = hub_, rid
        self.steps: list[dict] = []
        self.summary = ""
        self.status = "done"

    def step(self, title: str, desc: str = "", state: str = "ok", items: list[dict] | None = None) -> dict:
        s = {"title": title, "desc": desc, "state": state, "at": time.time(), "items": items or []}
        self.steps.append(s)
        self._save(current=title if state == "run" else None)
        return s

    def update(self, s: dict, **kw: Any) -> None:
        s.update(kw)
        self._save(current=s["title"] if s.get("state") == "run" else None)

    def item(self, s: dict, title: str, meta: str = "", state: str = "ok") -> None:
        s["items"].append({"title": title, "meta": meta, "state": state})
        self._save(current=f"{s['title']} · {title}")

    def _save(self, current: str | None = None) -> None:
        if self.h and self.id:
            with self.h.s.tx() as c:
                c.execute("UPDATE agent_run SET steps=?, current=? WHERE id=?",
                          (json.dumps(self.steps, ensure_ascii=False), current, self.id))


class AgentHub:
    def __init__(self, store: Store, *, news=None, community=None, catalog=None, programming=None):
        self.s, self.news, self.com, self.cat, self.prog = store, news, community, catalog, programming
        with store._wlock:
            store.db.executescript(SCHEMA)
        self._lock = threading.Lock()
        with self.s.tx() as c:                      # a run interrupted by a restart is not "working" forever
            c.execute("UPDATE agent_run SET status='failed', finished=?, summary=COALESCE(summary, '伺服器重新啟動，這次執行中斷') "
                      "WHERE status='running'", (time.time(),))

    # ------------------------------------------------------------ registry & config
    def config(self, key: str) -> dict:
        r = self.s.one("SELECT data FROM agent_config WHERE key=?", (key,))
        d = json.loads(r["data"]) if r else {}
        base = BUILTIN.get(key) or BUILTIN.get(d.get("type", ""), {})
        return {"autonomy": base.get("autonomy", "approve"), "paused": False, "instructions": ""} | d

    def set_config(self, key: str, patch: dict) -> dict:
        allowed = {"autonomy", "paused", "instructions", "time", "weekday", "name", "role", "theme"}
        cur = self.config(key)
        new = cur | {k: v for k, v in patch.items() if k in allowed}
        if new.get("autonomy") not in AUTONOMY:
            raise ValueError("autonomy")
        if "time" in patch and not _hhmm(str(patch["time"])):
            raise ValueError("時間格式是 HH:MM")
        meta = self.meta(key)
        if patch.get("paused") and not meta.get("pausable"):
            raise ValueError(f"{meta['name']} 不能暫停")
        with self.s.tx() as c:
            c.execute("INSERT INTO agent_config(key, data, updated) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET data=excluded.data, "
                      "updated=excluded.updated", (key, json.dumps(new, ensure_ascii=False), time.time()))
        self.event(key, f"設定已更新：{', '.join(sorted(k for k in patch if k in allowed))}")
        return new

    def keys(self) -> list[str]:
        extra = [r["key"] for r in self.s.q("SELECT key, data FROM agent_config ORDER BY key")
                 if r["key"] not in BUILTIN and not r["key"].startswith("_") and json.loads(r["data"]).get("type")]
        return ORDER + extra

    # ------------------------------------------------------------ "no objection → proceed" policy
    def policy(self) -> dict:
        r = self.s.one("SELECT data FROM agent_config WHERE key='_policy'")
        if not r:                                # first use: start the clock now, so a deploy does not approve old items at once
            with self.s.tx() as c:
                c.execute("INSERT OR IGNORE INTO agent_config(key, data, updated) VALUES('_policy',?,?)",
                          (json.dumps(POLICY | {"since": time.time()}), time.time()))
            r = self.s.one("SELECT data FROM agent_config WHERE key='_policy'")
        return POLICY | json.loads(r["data"])

    def set_policy(self, patch: dict) -> dict:
        cur = self.policy()
        new = cur | {k: patch[k] for k in ("auto", "minutes") if k in patch}
        new["auto"] = bool(new["auto"])
        if new["auto"] and not cur["auto"]:
            new["since"] = time.time()           # turning it back on does not approve what waited while it was off
        if int(new["minutes"]) not in POLICY_MINUTES:
            raise ValueError("等待時間只能是 " + "、".join(str(m) for m in POLICY_MINUTES) + " 分鐘")
        new["minutes"] = int(new["minutes"])
        with self.s.tx() as c:
            c.execute("INSERT INTO agent_config(key, data, updated) VALUES('_policy',?,?) ON CONFLICT(key) DO UPDATE SET "
                      "data=excluded.data, updated=excluded.updated", (json.dumps(new), time.time()))
        self.event("producer", "沒有反對就繼續：" + (f"開，等 {new['minutes']} 分鐘" if new["auto"] else "關，全部等你決定"))
        return new

    def _holds(self) -> dict[str, dict]:
        return {r["item"]: dict(r) for r in self.s.q("SELECT * FROM agent_hold")}

    def _unhold(self, item_id: str) -> None:
        with self.s.tx() as c:
            c.execute("DELETE FROM agent_hold WHERE item=?", (item_id,))

    def auto_proceed(self, now: float | None = None) -> list[str]:
        """Approve gates and publish drafts whose objection window has passed. Called every minute by the site."""
        now = now or time.time()
        done = []
        for it in self.inbox():
            if not it.get("auto_at") or it["auto_at"] > now:
                continue
            action = "publish" if it["type"] == "draft" else "approve"
            try:
                self.act(it["id"], action, by="auto")
                done.append(it["id"])
                self.event(it["agent"], f"沒有人反對，{self.policy()['minutes']} 分鐘後自動{'發布' if action == 'publish' else '核准'}：{it['title']}（{it['kind']}）")
            except Exception as e:  # noqa: BLE001
                self.event(it["agent"], f"自動{'發布' if action == 'publish' else '核准'}失敗：{it['title']}：{e}", "warn")
        return done

    def meta(self, key: str) -> dict:
        if key in BUILTIN:
            return BUILTIN[key] | {"key": key}
        r = self.s.one("SELECT data FROM agent_config WHERE key=?", (key,))
        if not r:
            raise KeyError(key)
        d = json.loads(r["data"])
        base = BUILTIN[d["type"]]
        return base | {"key": key, "name": d.get("name") or base["name"], "role": d.get("role") or base["role"], "custom": True}

    def create(self, kind: str, name: str, cfg: dict) -> str:
        if kind != "research":
            raise ValueError("目前只能新增研究員；其他角色已經有內建的一位")
        n = 2
        while self.s.one("SELECT 1 FROM agent_config WHERE key=?", (f"research-{n}",)):
            n += 1
        key = f"research-{n}"
        data = {"type": "research", "name": (name or f"研究員 {n}")[:16], "autonomy": cfg.get("autonomy", "approve"),
                "instructions": str(cfg.get("instructions") or "")[:2000], "weekday": int(cfg.get("weekday", 2)),
                "time": cfg.get("time") if _hhmm(str(cfg.get("time", ""))) else "10:00", "theme": str(cfg.get("theme") or "")[:200]}
        with self.s.tx() as c:
            c.execute("INSERT INTO agent_config(key, data, updated) VALUES(?,?,?)", (key, json.dumps(data, ensure_ascii=False), time.time()))
        self.event(key, f"新增智能體：{data['name']}")
        return key

    def schedule_label(self, key: str) -> str:
        m, c = self.meta(key), self.config(key)
        t = m["type"]
        if t == "news":
            return f"每天 {c.get('time') or _news_cfg('daily_at', '06:00')}"
        if t == "research":
            return f"每週{'一二三四五六日'[int(c.get('weekday', 2))]} {c.get('time') or '10:00'}"
        if t == "picker":
            return f"每週一 {c.get('time') or _news_cfg('weekly_at', '06:30')}"
        return {"art": "有新文章時，缺的每 30 分鐘再試", "producer": "有企劃時", "mod": "每 30 秒", "prog": "每 6 小時 · 週一 09:00",
                "cast": "有新提問時"}[t]

    # ------------------------------------------------------------ runs, state, counters, events
    @contextmanager
    def run(self, agent: str, title: str) -> Iterator[Run]:
        with self.s.tx() as c:
            rid = c.execute("INSERT INTO agent_run(agent, title, status, started) VALUES(?,?, 'running', ?)",
                            (agent, title, time.time())).lastrowid
        r = Run(self, int(rid))
        try:
            yield r
        except Exception as e:  # noqa: BLE001
            r.status, r.summary = "failed", r.summary or str(e)[:300]
            self._end(r)
            raise
        self._end(r)

    def _end(self, r: Run) -> None:
        with self.s.tx() as c:
            c.execute("UPDATE agent_run SET status=?, finished=?, summary=?, steps=?, current=NULL WHERE id=?",
                      (r.status, time.time(), r.summary, json.dumps(r.steps, ensure_ascii=False), r.id))

    def set_state(self, agent: str, state: str | None, reason: str = "") -> None:
        cur = self.s.one("SELECT state, reason FROM agent_state WHERE agent=?", (agent,))
        with self.s.tx() as c:
            if not state:
                c.execute("DELETE FROM agent_state WHERE agent=?", (agent,))
            elif not cur or cur["state"] != state:
                c.execute("INSERT OR REPLACE INTO agent_state(agent, state, reason, since) VALUES(?,?,?,?)", (agent, state, reason[:300], time.time()))
            elif cur["reason"] != reason[:300]:
                c.execute("UPDATE agent_state SET reason=? WHERE agent=?", (reason[:300], agent))
        if state and (not cur or cur["state"] != state):
            self.event(agent, f"{STATES.get(state, state)}：{reason}", "warn")
        if not state and cur:
            self.event(agent, f"恢復（原本{STATES.get(cur['state'], cur['state'])}）")

    def count(self, agent: str, kind: str, n: int = 1) -> None:
        if n <= 0:
            return
        with self.s.tx() as c:
            c.execute("INSERT INTO agent_count(agent, day, kind, n) VALUES(?,?,?,?) ON CONFLICT(agent, day, kind) DO UPDATE SET n=n+excluded.n",
                      (agent, now_local().date().isoformat(), kind, n))

    def counts(self, agent: str, day: str | None = None) -> dict[str, int]:
        day = day or now_local().date().isoformat()
        return {r["kind"]: int(r["n"]) for r in self.s.q("SELECT kind, n FROM agent_count WHERE agent=? AND day=?", (agent, day))}

    def event(self, agent: str, message: str, level: str = "info") -> None:
        with self.s.tx() as c:
            c.execute("INSERT INTO agent_event(agent, level, message, at) VALUES(?,?,?,?)", (agent, level, message[:500], time.time()))

    def events(self, agent: str, limit: int = 30, min_level: str | None = None) -> list[dict]:
        sql = "SELECT * FROM agent_event WHERE agent=?" + (" AND level IN ('warn','error')" if min_level == "warn" else "") + " ORDER BY at DESC LIMIT ?"
        return [dict(r) | {"time": _clock(r["at"])} for r in self.s.q(sql, (agent, limit))]

    def runs(self, agent: str, limit: int = 10) -> list[dict]:
        return [_run_pub(r) for r in self.s.q("SELECT * FROM agent_run WHERE agent=? ORDER BY started DESC LIMIT ?", (agent, limit))]

    # ------------------------------------------------------------ GPU
    def sample_gpu(self) -> dict | None:
        """Called every minute by the site ticker. Keeps 3 days of samples for the timeline."""
        try:
            from ..gpu import scheduler
            st = scheduler().status()
        except Exception as e:  # noqa: BLE001
            log.debug("gpu status: %s", e)
            return None
        g = (st.get("gpus") or [{}])[0]
        if not g:
            return None
        foreign = [{"pid": a["pid"], "name": a["name"], "gb": round(a["mb"] / 1024, 1), "user": _proc_user(a["pid"])} for a in st.get("foreign") or []]
        row = (time.time(), round(g.get("total_mb", 0) / 1024, 1), round(g.get("used_mb", 0) / 1024, 1), st.get("foreign_gb", 0.0),
               json.dumps(foreign, ensure_ascii=False))
        with self.s.tx() as c:
            c.execute("INSERT OR REPLACE INTO gpu_sample(at, total_gb, used_gb, foreign_gb, procs) VALUES(?,?,?,?,?)", row)
            c.execute("DELETE FROM gpu_sample WHERE at<?", (time.time() - 3 * 86400,))
        return {"total_gb": row[1], "used_gb": row[2], "foreign_gb": row[3], "foreign": foreign}

    def gpu(self) -> dict:
        try:
            from ..gpu import scheduler
            st = scheduler().status()
        except Exception:  # noqa: BLE001
            st = {}
        g = (st.get("gpus") or [None])[0]
        services = [{"name": n, "model": v.get("model"), "gb": v.get("vram_gb"), "external": v.get("external"), "leases": v.get("leases")}
                    for n, v in (st.get("services") or {}).items() if v.get("running")]
        foreign = [{"pid": a["pid"], "name": a["name"], "gb": round(a["mb"] / 1024, 1), "user": _proc_user(a["pid"]),
                    "cmd": _proc_cmd(a["pid"])} for a in st.get("foreign") or []]
        waiting = [{"agent": r["agent"], "name": self.meta(r["agent"])["name"], "reason": r["reason"], "since": r["since"],
                    "wait": _ago(r["since"])} for r in self.s.q("SELECT * FROM agent_state WHERE state='block'") if _known(self, r["agent"])]
        return {"available": bool(g), "total_gb": round(g["total_mb"] / 1024, 1) if g else None,
                "used_gb": round(g["used_mb"] / 1024, 1) if g else None, "util": g.get("util") if g else None,
                "services": services, "foreign": foreign, "foreign_gb": st.get("foreign_gb", 0.0), "waiting": waiting,
                "budget_gb": st.get("budget_gb")}

    # ------------------------------------------------------------ status of one agent
    def status(self, key: str, inbox: list[dict] | None = None) -> dict:
        m, c = self.meta(key), self.config(key)
        inbox = self.inbox() if inbox is None else inbox
        running = self.s.one("SELECT * FROM agent_run WHERE agent=? AND status='running' ORDER BY started DESC LIMIT 1", (key,))
        last = self.s.one("SELECT * FROM agent_run WHERE agent=? AND status!='running' ORDER BY started DESC LIMIT 1", (key,))
        blk = self.s.one("SELECT * FROM agent_state WHERE agent=? AND state='block'", (key,))
        mine = [i for i in inbox if i["agent"] == key and i["type"] != "blocked"]
        today = now_local().date()
        doing, state = "", "idle"
        if c.get("paused"):
            state, doing = "paused", "已暫停，排程不會執行"
        elif running:
            state = "work"
            doing = running["current"] or running["title"]
        elif mine:
            state = "wait"
            doing = mine[0]["title"] + (f" 等 {len(mine)} 件" if len(mine) > 1 else "") + f" · 已等 {mine[0]['wait']}"
        elif blk:
            state, doing = "block", blk["reason"]
        elif last and now_local(last["started"]).date() == today:
            state = "done" if last["status"] == "done" else "block"
            doing = f"{last['title']}：{last['summary'] or ('完成' if last['status'] == 'done' else '失敗')} · {_clock(last['started'])}"
        out = self._live(key, m["type"])
        if not doing:
            doing = out.get("idle") or (f"上次：{last['title']} · {_day_clock(last['started'])}" if last else "還沒有執行紀錄")
        return {"key": key, "name": m["name"], "role": m["role"], "icon": m["icon"], "type": m["type"], "state": state,
                "state_label": STATES[state], "doing": doing, "next": self.next_run(key), "today": out.get("today", "—"),
                "progress": out.get("progress"), "schedule": self.schedule_label(key), "autonomy": c["autonomy"],
                "autonomy_label": AUTONOMY[c["autonomy"]], "pausable": m.get("pausable", False), "assign": m.get("assign", False),
                "custom": m.get("custom", False), "waiting": len(mine)}

    def _live(self, key: str, t: str) -> dict:
        """What the agent produced today and what it is doing between runs (from the data it owns)."""
        day = now_local().date().isoformat()
        if t == "news" and self.news:
            n = self.s.one("SELECT COUNT(*) n FROM article WHERE day=? AND kind!='report' AND status IN ('live','draft')", (day,))["n"]
            return {"today": f"{n} 篇"}
        if t == "research" and self.news:
            n = self.s.one("SELECT COUNT(*) n FROM article WHERE kind='report' AND date(created, 'unixepoch', '+8 hours')=? ", (day,))["n"]
            return {"today": f"{n} 份" if n else "—"}
        if t == "art" and self.news:
            n = self.s.one("SELECT COUNT(*) n FROM article WHERE day=? AND cover IS NOT NULL", (day,))["n"]
            miss = self.s.one("SELECT COUNT(*) n FROM article WHERE status='live' AND cover IS NULL AND day>=?",
                              ((now_local().date() - timedelta(days=6)).isoformat(),))["n"]
            return {"today": f"{n} 張", "idle": f"還缺 {miss} 張封面，每 30 分鐘再試" if miss else "最近 7 天的封面都畫好了"}
        if t == "producer":
            ps = _projects()
            run_ = [p for p in ps if p.get("status") == "running"]
            return {"today": f"{len(run_)} 部製作中" if run_ else "—", "idle": f"{len(run_)} 部製作中" if run_ else "沒有製作中的影片"}
        if t in ("mod", "cast"):
            cs = self.counts(key)
            if t == "mod":
                pend = sum(len(v) for k, v in (self.com.pending_ai() if self.com else {}).items() if k != "replies")
                return {"today": f"{cs.get('checked', 0)} 則", "idle": f"等待複查 {pend} 則 · 每 30 秒一輪" if pend else "目前沒有待複查的內容"}
            pend = len(self.com.pending_ai().get("replies", [])) if self.com else 0
            return {"today": f"{cs.get('replied', 0)} 則", "idle": f"{pend} 則提問等待回覆" if pend else "目前沒有待回覆的提問"}
        if t == "prog" and self.prog:
            at = self.prog.topics().get("at")
            return {"idle": f"上次歸納主題 {_day_clock(at)}" if at else "", "today": "—"}
        return {}

    def next_run(self, key: str) -> str:
        m, c = self.meta(key), self.config(key)
        if c.get("paused"):
            return "暫停中"
        now = now_local()
        t = m["type"]
        if t == "news":
            hh, mm = _hhmm(c.get("time") or _news_cfg("daily_at", "06:00"))
            nxt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if nxt <= now:
                nxt += timedelta(days=1)
            return _rel_day(nxt)
        if t in ("research", "picker"):
            wd = int(c.get("weekday", 2 if t == "research" else 0))
            hh, mm = _hhmm(c.get("time") or ("10:00" if t == "research" else _news_cfg("weekly_at", "06:30")))
            nxt = now.replace(hour=hh, minute=mm, second=0, microsecond=0) + timedelta(days=(wd - now.weekday()) % 7)
            if nxt <= now:
                nxt += timedelta(days=7)
            return _rel_day(nxt)
        return {"art": "有新文章時", "producer": "有企劃時", "mod": "持續", "prog": "每 6 小時", "cast": "有新提問時"}[t]

    def overview(self) -> dict:
        inbox = self.inbox()
        agents = [self.status(k, inbox) for k in self.keys()]
        day = now_local().date().isoformat()
        done = self.s.one("SELECT COUNT(*) n FROM agent_run WHERE status='done' AND started>=?", (_day_start(),))["n"]
        return {"agents": agents, "inbox": inbox, "gpu": self.gpu(), "timeline": self.timeline(),
                "summary": {"done": int(done), "working": sum(a["state"] == "work" for a in agents), "inbox": len(inbox),
                            "oldest": inbox[0]["wait"] if inbox else None, "blocked": [a["name"] for a in agents if a["state"] == "block"]},
                "now": now_local().strftime("%H:%M"), "date": _date_label(now_local().date()), "day": day}

    def timeline(self) -> dict:
        start = _day_start()
        lanes = {k: [] for k in self.keys()}
        for r in self.s.q("SELECT agent, title, status, started, finished FROM agent_run WHERE started>=? OR finished>=? OR status='running'",
                          (start, start)):
            if r["agent"] in lanes:
                a = max(r["started"], start)
                b = r["finished"] or time.time()
                lanes[r["agent"]].append({"from": (a - start) / 3600, "to": max((b - start) / 3600, (a - start) / 3600 + 0.05),
                                          "title": r["title"], "status": r["status"]})
        for i in self.inbox():                   # waiting on a person is visible time too
            if i["agent"] in lanes and i["type"] != "blocked":
                a = max(i["since"], start)
                lanes[i["agent"]].append({"from": (a - start) / 3600, "to": (time.time() - start) / 3600, "title": "等你決定", "status": "wait"})
        for r in self.s.q("SELECT * FROM agent_state WHERE state='block'"):
            if r["agent"] in lanes:
                a = max(r["since"], start)
                lanes[r["agent"]].append({"from": (a - start) / 3600, "to": (time.time() - start) / 3600, "title": "受阻", "status": "block"})
        bands, cur = [], None
        for r in self.s.q("SELECT at, foreign_gb FROM gpu_sample WHERE at>=? ORDER BY at", (start,)):
            busy = (r["foreign_gb"] or 0) >= 8
            h = (r["at"] - start) / 3600
            if busy and cur is None:
                cur = h
            if not busy and cur is not None:
                bands.append({"from": cur, "to": h})
                cur = None
        if cur is not None:
            bands.append({"from": cur, "to": (time.time() - start) / 3600})
        return {"now": (time.time() - start) / 3600, "lanes": [{"key": k, "name": self.meta(k)["name"], "segs": v} for k, v in lanes.items()],
                "foreign": bands}


    # ------------------------------------------------------------ one agent in full
    def detail(self, key: str) -> dict:
        m, c = self.meta(key), self.config(key)
        st = self.status(key)
        runs = self.runs(key, 12)
        week = now_local() - timedelta(days=7)
        recent = [r for r in runs if r["started"] >= week.timestamp()]
        out = {"status": st, "meta": {k: m.get(k) for k in ("name", "role", "icon", "type", "tools", "gpu", "handoff", "rules", "pausable", "assign", "custom")},
               "config": c, "autonomy_options": AUTONOMY, "schedule": self.schedule_label(key), "runs": runs,
               "events": self.events(key, 20, "warn"), "outputs": self._outputs(key, m["type"]),
               "metrics": {"runs": len(recent), "ok": sum(r["status"] == "done" for r in recent),
                           "failed": sum(r["status"] == "failed" for r in recent),
                           "avg_min": round(sum(r["minutes"] for r in recent) / len(recent), 1) if recent else None}}
        if m["type"] == "news" and self.news:
            out["metrics"] |= self._news_metrics()
        return out

    def _news_metrics(self) -> dict:
        since = (now_local().date() - timedelta(days=6)).isoformat()
        days = {r["day"] for r in self.s.q("SELECT DISTINCT day FROM article WHERE kind!='report' AND day>=?", (since,))}
        rows = list(self.s.q("SELECT body, sources, cover FROM article WHERE kind!='report' AND status='live' AND day>=?", (since,)))
        chars = [sum(len(str(x)) for sec in json.loads(r["body"]).get("sections") or [] for x in sec.get("paragraphs") or []) for r in rows]
        return {"days": len(days), "articles": len(rows), "avg_chars": int(sum(chars) / len(chars)) if chars else 0,
                "avg_sources": round(sum(len(json.loads(r["sources"])) for r in rows) / len(rows), 1) if rows else 0,
                "covers": sum(1 for r in rows if r["cover"])}

    def _outputs(self, key: str, t: str) -> list[dict]:
        if t in ("news", "research", "art") and self.news:
            if t == "research":
                rows = self.s.q("SELECT * FROM article WHERE kind='report' AND status IN ('live','draft') AND body LIKE ? ORDER BY created DESC LIMIT 8",
                                (f'%"agent": "{key}"%',))
            else:
                rows = self.s.q("SELECT * FROM article WHERE kind!='report' AND status IN ('live','draft') ORDER BY day DESC, rank LIMIT 10")
            out = []
            for a in rows:
                b = json.loads(a["body"])
                chars = sum(len(str(x)) for sec in b.get("sections") or [] for x in sec.get("paragraphs") or [])
                fb = self.news.counts(a["id"])
                out.append({"slug": a["slug"], "title": a["title"], "day": a["day"], "kind": a["kind"], "template": a["template"],
                            "chars": chars, "sources": len(json.loads(a["sources"])), "status": a["status"], "cover": bool(a["cover"]),
                            "cover_url": f"/media/n/{a['slug']}.jpg" if a["cover"] and a["status"] == "live" else None,
                            "feedback": fb, "url": f"/news/{a['slug']}"})
            return out
        if t == "producer":
            return [{"id": p["id"], "title": (p.get("brief") or {}).get("news_title") or ((p.get("brief") or {}).get("prompt") or "")[:40],
                     "pipeline": p.get("pipeline"), "status": p.get("status"), "stage": p.get("stage"), "owner": p.get("owner") or "",
                     "created": _day_clock(p.get("created")), "url": f"/studio/board#{p['id']}"} for p in _projects()[:12]]
        if t == "picker" and self.news:
            return [{"key": r["key"], "status": r["status"], **(json.loads(r["result"]) if r["result"] else {})}
                    for r in self.s.q("SELECT * FROM news_run WHERE kind='weekly' ORDER BY started DESC LIMIT 6")]
        if t == "prog" and self.prog:
            return [{"title": x.get("title"), "meta": f"{len(x.get('videos') or [])} 部"} for x in self.prog.topics().get("topics", [])]
        if t in ("mod", "cast"):
            days = [(now_local().date() - timedelta(days=i)).isoformat() for i in range(7)]
            return [{"day": d, **self.counts(key, d)} for d in days]
        return []

    # ------------------------------------------------------------ inbox: everything waiting on a person
    def inbox(self) -> list[dict]:
        items: list[dict] = []
        for p in _projects():
            if p.get("status") in CLOSED:                    # 已取消、已取代、已完成的專案不再等人
                continue
            for g, rec in (p.get("gates") or {}).items():
                if rec.get("status") != "awaiting":
                    continue
                brief = p.get("brief") or {}
                checks, suggest = _project_checks(p)
                title = brief.get("news_title") or _article_title(self, brief.get("source_article")) or (brief.get("prompt") or p["id"])[:40]
                kind = {"editor": "每週影片（編輯選）", "audience": "每週影片（觀眾選）"}.get(brief.get("news_pick") or "", "影片")
                summ = _gate_summary(p, g)
                blocker = "品質檢查未通過，不會自動上架；請看過再決定" if g == "publish" and isinstance(summ, dict) and summ.get("qa") == "fail" else None
                items.append({"id": f"gate:{p['id']}:{g}", "type": "gate", "agent": "producer", "title": title,
                              "kind": f"{_GATE.get(g, g)}關卡 · {kind}", "since": rec.get("at") or p.get("created", time.time()),
                              "project": p["id"], "gate": g, "pipeline": p.get("pipeline"), "summary": summ, "blocker": blocker,
                              "reason": brief.get("news_note"), "checks": checks, "suggest": suggest,
                              "next": "製片開始做下一個階段；下一個關卡完成後會再回到這裡。", "owner": p.get("owner") or ""})
        if self.news:
            for a in self.s.q("SELECT * FROM article WHERE status='draft' ORDER BY created"):
                body = json.loads(a["body"])
                chars = sum(len(str(x)) for s in body.get("sections") or [] for x in s.get("paragraphs") or [])
                items.append({"id": f"draft:{a['slug']}", "type": "draft", "agent": body.get("agent") or ("research" if a["kind"] == "report" else "news"),
                              "title": a["title"], "kind": "發布前看過 · " + ("研究報告" if a["kind"] == "report" else "報導"),
                              "since": a["created"], "slug": a["slug"], "summary": a["dek"],
                              "checks": _draft_checks(body, json.loads(a["sources"]), chars),
                              "next": "發布到網站（報導頁與首頁）；之後可以撤回。"})
        if self.com:
            for r in self.com.reviews("open"):
                d = r.get("detail") or {}
                kind = {"report": "檢舉", "wish": "許願達門檻", "listing": "上架申請"}.get(r["kind"], r["kind"])
                items.append({"id": f"review:{r['id']}", "type": "review", "agent": "mod" if r["kind"] == "report" else "producer",
                              "title": (d.get("text") or r.get("summary") or "")[:60] or kind, "kind": kind, "since": r["created"],
                              "review": r["id"], "review_kind": r["kind"], "summary": r.get("summary"), "detail": d,
                              "next": {"report": "確認違規會依次數處置作者（提醒 → 禁言 24 小時 → 停權 30 天）。",
                                       "wish": "核准後交給製片排進製作。", "listing": "核准後作品出現在公開網站。"}.get(r["kind"], "")})
        for r in self.s.q("SELECT * FROM agent_state WHERE state='block'"):
            if not _known(self, r["agent"]):
                continue
            items.append({"id": f"blocked:{r['agent']}", "type": "blocked", "agent": r["agent"], "title": f"{self.meta(r['agent'])['name']}受阻",
                          "kind": "受阻", "since": r["since"], "summary": r["reason"],
                          "next": "不需要核准。可以等它自動重試，或通知佔用 GPU 的行程的負責人；Midea 不會停掉不是自己啟動的行程。"})
        pol, holds = self.policy(), self._holds()
        for i in items:
            i["auto_at"], i["auto"] = None, None
            if i["type"] not in ("gate", "draft") or i.get("owner"):     # 創作者自己的關卡由創作者決定
                continue
            if i["type"] == "draft" and not i.get("blocker") and any(not c.get("ok") for c in i.get("checks") or []):
                i["blocker"] = "自我檢查有項目未通過，不會自動發布；請看過再決定"
            if i["id"] in holds:
                i["auto"] = "已暫緩：等你決定，不會自動繼續"
                i["held"] = True
            elif i.get("blocker"):
                i["auto"] = i["blocker"]
            elif pol["auto"]:
                i["auto_at"] = max(i["since"], float(pol.get("since") or 0)) + pol["minutes"] * 60
                verb = "發布" if i["type"] == "draft" else "核准"
                i["auto"] = f"沒有人反對的話，{_day_clock(i['auto_at'])} 自動{verb}"
        for i in items:
            i["wait"] = _ago(i["since"])
            i["late"] = time.time() - i["since"] > 86400
            i["agent_name"] = self.meta(i["agent"])["name"] if _known(self, i["agent"]) else i["agent"]
        items.sort(key=lambda i: i["since"])
        return items

    def flow(self) -> dict:
        inbox = self.inbox()
        cols = {"scheduled": [], "running": [], "wait": [], "block": [], "done": []}
        for k in self.keys():
            st = self.status(k, inbox)
            nx = st["next"]
            if nx not in ("持續", "有新文章時", "有企劃時", "有新提問時", "暫停中"):
                cols["scheduled"].append({"agent": k, "name": st["name"], "icon": st["icon"], "title": _next_title(st["type"]), "meta": nx})
            if st["state"] == "work":
                cols["running"].append({"agent": k, "name": st["name"], "icon": st["icon"], "title": st["doing"], "meta": "", "progress": st["progress"]})
        for i in inbox:
            col = "block" if i["type"] == "blocked" else "wait"
            cols[col].append({"agent": i["agent"], "name": i["agent_name"], "icon": self.meta(i["agent"])["icon"], "title": i["title"],
                              "meta": f"{i['kind']} · 已等 {i['wait']}", "id": i["id"]})
        for r in self.s.q("SELECT * FROM agent_run WHERE status='done' AND started>=? ORDER BY started DESC LIMIT 12", (_day_start(),)):
            if _known(self, r["agent"]):
                m = self.meta(r["agent"])
                cols["done"].append({"agent": r["agent"], "name": m["name"], "icon": m["icon"], "title": r["summary"] or r["title"], "meta": _clock(r["started"])})
        states = {k: self.status(k, inbox)["state"] for k in self.keys()}
        return {"columns": cols, "states": states}

    # ------------------------------------------------------------ actions on inbox items
    def act(self, item_id: str, action: str, note: str = "", by: str = "") -> dict:
        kind, _, rest = item_id.partition(":")
        if action == "hold" and kind in ("gate", "draft"):
            with self.s.tx() as c:
                c.execute("INSERT OR REPLACE INTO agent_hold(item, by, note, at) VALUES(?,?,?,?)", (item_id, by, note, time.time()))
            self.event("producer" if kind == "gate" else "news", f"暫緩自動繼續：{item_id}" + (f"（{note}）" if note else ""))
            return {"ok": True, "held": True}
        if action == "resume" and kind in ("gate", "draft"):
            self._unhold(item_id)
            return {"ok": True, "held": False}
        self._unhold(item_id)
        if kind == "gate":
            pid, _, gate = rest.rpartition(":")
            return _gate_action(self, pid, gate, action, note, by)
        if kind == "draft" and self.news:
            if action == "publish":
                self.news.set_status(rest, "live", "沒有人反對，自動發布" if by == "auto" else f"{by} 核准發布")
                with self.s.tx() as c:
                    c.execute("UPDATE article SET day=? WHERE slug=? AND kind='report'", (now_local().date().isoformat(), rest))
                self.event("research" if rest else "news", f"已發布：{rest}")
                return {"ok": True, "published": rest}
            if action == "reject":
                self.news.set_status(rest, "hidden", note or "退回")
                return {"ok": True}
        if kind == "review" and self.com:
            return {"ok": True, **self.com.resolve(int(rest), action, by=by, note=note)}
        if kind == "blocked":
            if action == "retry":
                self.set_state(rest, None)
                self._kick(rest)
                return {"ok": True}
        raise ValueError("這個動作不適用")

    def _kick(self, key: str) -> None:
        t = self.meta(key)["type"]
        if t == "art" and self.news:
            self.news._cover_try = 0
        if t in ("cast", "mod") and self.com:
            pass   # the worker runs every 30 s anyway


# ================================================================================================ helpers
_GATE = {"proposal": "企劃", "concept": "創意", "concepts": "創意", "storyboard": "分鏡", "script": "腳本", "scene_plan": "場景規劃",
         "assets": "素材", "publish": "上架", "final": "成片", "cast": "選角", "look": "視覺", "product": "商品", "tryon": "定裝", "copy": "文案"}
CLOSED = ("cancelled", "superseded", "done")


def _projects() -> list[dict]:
    out = []
    try:
        ws = settings().workspace
        for pj in sorted(ws.glob("*/project.json"), reverse=True)[:80]:
            try:
                out.append(json.loads(pj.read_text(encoding="utf-8")))
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return out


def _project_checks(p: dict) -> tuple[list[dict], dict | None]:
    brief, checks, suggest = p.get("brief") or {}, [], None
    if brief.get("source_article"):
        ok = p.get("pipeline") in NEWS_PIPELINES
        checks.append({"ok": ok, "text": f"管線：{p.get('pipeline')}" + ("" if ok else "（新聞解說片建議 animated-explainer）")})
        if not ok:
            suggest = {"action": "switch", "pipeline": "animated-explainer",
                       "text": f"自動路由選了「{p.get('pipeline')}」，但這是一支新聞解說片。建議改用「animated-explainer」重新建立（原專案標成已取代）。",
                       "label": "改用 animated-explainer 重新建立"}
    if brief.get("duration_s"):
        checks.append({"ok": True, "text": f"{int(brief['duration_s'])} 秒 · {brief.get('aspect') or '依管線'}"})
    if brief.get("actors"):
        checks.append({"ok": True, "text": "主播是平台演員；片尾寫「演員皆為虛擬角色」"})
    return checks, suggest


def _gate_summary(p: dict, gate: str) -> Any:
    s = ((p.get("gates") or {}).get(gate) or {}).get("summary")
    if s:
        return s
    try:
        f = settings().workspace / p["id"] / "stages" / f"{gate}.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        return {k: d[k] for k in list(d)[:8]} if isinstance(d, dict) else d
    except Exception:  # noqa: BLE001
        return None


def _gate_action(h: AgentHub, pid: str, gate: str, action: str, note: str, by: str) -> dict:
    from ..project import Project
    from ..pipelines import run_async
    from ..web import app as board
    p = Project(pid)
    d = p.load()
    if d.get("status") in CLOSED:                         # 重複按、或別的分頁已處理過
        return {"ok": True, "already": d.get("status"), "project": d.get("superseded_by")}
    if ((d.get("gates") or {}).get(gate) or {}).get("status") != "awaiting":
        return {"ok": True, "already": "decided"}
    if action in ("approve", "reject"):
        p.decide_gate(gate, action == "approve", note, None, by=by)
        if not (pid in board._runs and board._runs[pid].is_alive()) and settings().mode != "mock":
            board._runs[pid] = run_async(p)
        h.event("producer", f"{'核准' if action == 'approve' else '退回'}「{_GATE.get(gate, gate)}」關卡：{pid}" + (f"（{note}）" if note else ""))
        return {"ok": True}
    if action == "switch":
        brief = dict(d.get("brief") or {})
        new = Project.create(brief, "animated-explainer", owner=d.get("owner") or "")
        p.update(lambda x: (x.update(status="superseded", superseded_by=new.id), x["gates"][gate].update(status="superseded")))
        if h.news and brief.get("source_article"):
            with h.s.tx() as c:
                c.execute("UPDATE article SET video_project=? WHERE slug=?", (new.id, brief["source_article"]))
        if settings().mode != "mock":
            board._runs[new.id] = run_async(new)
        h.event("producer", f"改用 animated-explainer 重新建立：{pid} → {new.id}")
        return {"ok": True, "project": new.id}
    if action == "cancel":
        p.update(lambda x: (x.update(status="cancelled"), x["gates"][gate].update(status="cancelled")))
        _relink_article(h, pid, (d.get("brief") or {}).get("source_article"))
        h.event("producer", f"取消製作：{pid}" + (f"（{note}）" if note else ""), "warn")
        return {"ok": True}
    raise ValueError("這個動作不適用")


def _draft_checks(body: dict, sources: list, chars: int) -> list[dict]:
    from . import news_quality as Q
    if body.get("frame") or body.get("quality"):
        return Q.checks(body, sources)
    return [{"ok": True, "text": f"{chars:,} 字、{len(body.get('sections') or [])} 節"},
            {"ok": len(sources) >= 3, "text": f"{len(sources)} 個來源"}]


def _relink_article(h: AgentHub, pid: str, slug: str | None) -> None:
    """When the project an article points to is cancelled, point the article at another live project made from it."""
    if not slug or not h.news:
        return
    a = h.news.get(slug)
    if not a or a["video_project"] != pid:
        return
    others = [p for p in _projects() if p["id"] != pid and (p.get("brief") or {}).get("source_article") == slug
              and p.get("status") not in ("cancelled", "superseded")]
    nxt = sorted(others, key=lambda p: (p.get("status") != "done", -float(p.get("created") or 0)))[0]["id"] if others else None
    if not nxt:
        return
    with h.s.tx() as c:
        c.execute("UPDATE article SET video_project=? WHERE slug=?", (nxt, slug))
    h.event("picker", f"《{a['title']}》的影片改指向 {nxt}")


def _article_title(h: AgentHub, slug: str | None) -> str | None:
    if not slug or not h.news:
        return None
    a = h.news.get(slug)
    return a["title"] if a else None


def _next_title(t: str) -> str:
    return {"news": "下一批 5 篇報導", "research": "下一份專題研究", "picker": "下週兩部報導影片", "prog": "下一次主題歸納"}.get(t, "")


def _known(h: AgentHub, key: str) -> bool:
    try:
        h.meta(key)
        return True
    except KeyError:
        return False


def _news_cfg(key: str, default: Any) -> Any:
    v = settings().get(f"site.news.{key}")
    return default if v is None else v


def _hhmm(s: str) -> tuple[int, int] | None:
    try:
        hh, mm = (int(x) for x in s.split(":"))
        return (hh, mm) if 0 <= hh < 24 and 0 <= mm < 60 else None
    except Exception:  # noqa: BLE001
        return None


def _day_start() -> float:
    n = now_local()
    return n.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def _clock(ts: float | None) -> str:
    return now_local(ts).strftime("%H:%M") if ts else ""


WEEK = "一二三四五六日"


def _date_label(d: date) -> str:
    return f"{d.month}/{d.day}（{WEEK[d.weekday()]}）"


def _day_clock(ts: float | None) -> str:
    if not ts:
        return ""
    t = now_local(ts)
    today = now_local().date()
    return t.strftime("%H:%M") if t.date() == today else f"{t.month}/{t.day} {t.strftime('%H:%M')}"


def _rel_day(t: datetime) -> str:
    today = now_local().date()
    if t.date() == today:
        return f"今天 {t.strftime('%H:%M')}"
    if t.date() == today + timedelta(days=1):
        return f"明天 {t.strftime('%H:%M')}"
    return f"{_date_label(t.date())} {t.strftime('%H:%M')}"


def _ago(ts: float) -> str:
    s = max(0, time.time() - ts)
    if s < 3600:
        return f"{max(1, int(s // 60))} 分"
    if s < 86400:
        return f"{int(s // 3600)} 小時"
    return f"{int(s // 86400)} 天"


def _run_pub(r) -> dict:
    return {"id": r["id"], "title": r["title"], "status": r["status"], "started": r["started"], "finished": r["finished"],
            "when": f"{_date_label(now_local(r['started']).date())} {_clock(r['started'])}",
            "minutes": round(((r["finished"] or time.time()) - r["started"]) / 60, 1), "summary": r["summary"],
            "steps": json.loads(r["steps"] or "[]"), "current": r["current"]}


def _proc_user(pid: int) -> str:
    try:
        import pwd
        import os
        return pwd.getpwuid(os.stat(f"/proc/{pid}").st_uid).pw_name
    except Exception:  # noqa: BLE001
        return ""


def _proc_cmd(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode(errors="replace").strip()[:200]
    except Exception:  # noqa: BLE001
        return ""
