"""研究員: a weekly long-form research report (5,000–8,000 字) on a theme that keeps coming up in the week's reports.

Steps (each shown in the console's run trace):
  1. 找主題      Qwen reads the last 7 days of reports (titles + deks) and the agent's instructions, and proposes a theme,
                 a research question, related report slugs and English search queries. An assigned theme skips this.
  2. 讀資料      the related Midea reports, their original sources, Hacker News stories and arXiv abstracts for each
                 query — numbered parts for citation (budget ~40,000 characters, at least `min_sources`).
  3. 寫報告      6–10 sections with citations, key findings, open questions; checked for length and sources and
                 rewritten once when short.
  4. 送審或發布   status `draft` (等你看過) unless the agent's autonomy is 「發布後可撤回」, then a cover.

Reports are articles with kind `report` / template `report`; they never take one of the daily five slots.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from ..log import get_logger
from . import agents as AG
from .programming import now_local

log = get_logger("site.research")

THEME_SYSTEM = (
    "You are the research editor of Midea (Traditional Chinese). From this week's reports choose ONE theme that several "
    "reports touch and that deserves a long research report: a real question with evidence on several sides. Follow the "
    "editor's instructions if given. Return {\"theme\": \"主題（繁中，≤ 20 字）\", \"question\": \"研究問題（繁中，一句）\", "
    "\"related\": [\"slug\", ...] (2–6 slugs from the list), \"queries\": [\"english search keywords\", ...] (2–4)}.")

REPORT_SYSTEM = (
    "You are Midea's research analyst. Write a LONG research report in Traditional Chinese (Taiwan usage) answering the "
    "research question: calm, precise, no exclamation marks, no emoji, no hype words. Put a space between Chinese and "
    "Latin letters or digits. Use ONLY facts, numbers, names and quotes in the SOURCE parts and cite them inline like [3] "
    "or [2][5]; every paragraph that states a fact has a citation. Say plainly what is not known. Structure: what the "
    "question is and why now; background; the main approaches or positions (one section each when they differ); the "
    "evidence and numbers; risks and open problems; what to watch. Explain jargon in one clause.\n"
    "Return JSON: {{\"title\": str (≤ 30 字), \"dek\": str (≤ 80 字), \"points\": [3–5 key findings, one sentence each, "
    "with citations], \"sections\": [{{\"heading\": str (≤ 16 字), \"paragraphs\": [3–5 paragraphs]}}] (6–10 sections, "
    "together {min_chars}–{max_chars} 字), \"follow\": [2–4 open questions], \"why\": str (≤ 60 字), \"tags\": [≤ 4], "
    "\"cover_prompt\": \"ENGLISH, one sentence, editorial illustration of the idea, no text, no logos, no real people\"}}.")


def due_researchers(newsroom, hub, now: datetime) -> list[str]:
    """Research agents whose weekly slot passed within the last day and that have not run for it yet."""
    out = []
    for key in hub.keys():
        m = hub.meta(key)
        if m["type"] != "research":
            continue
        c = hub.config(key)
        if c.get("paused"):
            continue
        wd = int(c.get("weekday", 2))
        hh, mm = (int(x) for x in str(c.get("time") or "10:00").split(":"))
        slot = now.replace(hour=hh, minute=mm, second=0, microsecond=0) - timedelta(days=(now.weekday() - wd) % 7)
        if now < slot or now - slot > timedelta(days=1):       # 錯過超過一天就等下週，不在部署當下補寫
            continue
        r = newsroom.s.one("SELECT status, tries, started FROM news_run WHERE kind=? AND key=?", (f"research:{key}", slot.date().isoformat()))
        if r and not (r["status"] == "failed" and r["tries"] < 2 and time.time() - r["started"] > 3600):
            continue
        # 剛被手動要求寫過一份（立即執行／交代主題）就不再自動寫同一週的
        manual = newsroom.s.one("SELECT 1 FROM news_run WHERE kind=? AND key!=? AND status IN ('running','done') AND started>?",
                                (f"research:{key}", slot.date().isoformat(), slot.timestamp() - 3 * 86400))
        if not manual:
            out.append(key)
    return out


class Researcher:
    def __init__(self, newsroom, key: str = "research"):
        self.n, self.key = newsroom, key
        self.s = newsroom.s

    def config(self) -> dict:
        h = AG.hub()
        return h.config(self.key) if h else {"autonomy": "approve", "instructions": ""}

    def run_weekly(self, now: datetime | None = None, theme: str | None = None, force: bool = False) -> dict:
        theme = (theme or '').strip() or None
        now = now or now_local()
        c = self.config()
        wd = int(c.get("weekday", 2))
        hh, mm = (int(x) for x in str(c.get("time") or "10:00").split(":"))
        slot = now.replace(hour=hh, minute=mm, second=0, microsecond=0) - timedelta(days=(now.weekday() - wd) % 7)
        kind, key = f"research:{self.key}", (slot.date().isoformat() if not (theme or force) else f"assign-{int(time.time())}")
        if not self.n._start(kind, key):
            return {"skipped": True}
        try:
            out = self.write_report(theme)
            self.n._finish(kind, key, True, out)
            return out
        except Exception as e:  # noqa: BLE001
            log.exception("research report failed")
            self.n._finish(kind, key, False, error=str(e)[:500])
            return {"error": str(e)}

    def write_report(self, theme: str | None = None) -> dict:
        from .news import _ask, _clean, _spaced, _strip, is_mock
        c = self.config()
        name = AG.hub().meta(self.key)["name"] if AG.hub() else "研究員"
        with AG.run(self.key, "專題研究" if not theme else f"交代的研究：{theme[:20]}") as r:
            st = r.step("找主題", "讀最近 7 天的報導…", "run")
            week = list(self.s.q("SELECT slug, title, dek, sources, body FROM article WHERE status='live' AND kind!='report' AND day>=? "
                                 "ORDER BY day DESC", ((now_local().date() - timedelta(days=7)).isoformat(),)))
            if is_mock():
                plan = {"theme": theme or "AI 代理的安全圍欄", "question": "AI 代理越來越能自己動手，怎麼替它設下圍欄？",
                        "related": [w["slug"] for w in week[:3]], "queries": ["ai agent guardrails"]}
            else:
                lst = [{"slug": w["slug"], "title": w["title"], "dek": w["dek"]} for w in week[:40]]
                user = json.dumps({"reports": lst, "instructions": c.get("instructions") or "", "assigned_theme": theme or c.get("theme") or ""},
                                  ensure_ascii=False)
                plan = _ask("research_theme", THEME_SYSTEM, user, max_tokens=2048)
            r.update(st, state="ok", desc=f"主題：{plan.get('theme')} · 問題：{plan.get('question')}")
            st = r.step("讀資料", "收集來源…", "run")
            pack = self.gather(plan, week)
            r.update(st, state="ok" if len(pack.sources) >= int(c.get("min_sources", 8)) else "warn",
                     desc=f"讀了 {len(pack.sources)} 個來源、約 {sum(len(p) for p in pack.parts):,} 字",
                     items=[{"title": s_["source"], "meta": f"[{s_['n']}]", "state": "ok"} for s_ in pack.sources[:24]])
            st = r.step("寫報告", "Qwen 撰寫中…", "run")
            if is_mock():
                from . import news_quality as Q
                art = _mock_report(plan)
                fr = Q.mock_frame(art["title"])
                for sec in art.get("sections") or []:
                    sec.setdefault("point", (sec.get("paragraphs") or [""])[0][:60])
                art.setdefault("use", {"for": fr["reader"], "takeaway": fr["takeaway"], "do": fr["use"]})
                art["frame"] = {k: fr[k] for k in ("reader", "question", "takeaway", "use", "beats")}
                art["quality"] = {"lint": Q.lint(art), "critic_ok": True, "problems": [], "ok": not Q.lint(art)}
            else:
                min_c, max_c = int(c.get("min_chars", 4000)), int(c.get("max_chars", 8000))
                from . import news_quality as Q
                source = pack.text()
                frame = Q.plan_frame(_ask, "研究報告", str(plan.get("theme") or ""), str(plan.get("question") or ""), source,
                                     c.get("instructions") or "")
                sys = REPORT_SYSTEM.format(min_chars=min_c, max_chars=max_c) + Q.FRAME_RULES
                payload = {"theme": plan.get("theme"), "question": plan.get("question"), "FRAME": frame, "SOURCE": source}
                if c.get("instructions"):
                    payload["EDITOR_NOTE"] = c["instructions"]
                user = json.dumps(payload, ensure_ascii=False)
                art = _ask("research_write", sys, user, max_tokens=24000)
                probs = check_report(art, min_c)
                if probs:
                    art = _ask("research_write", sys, user + "\n\nThe previous draft had problems: " + "; ".join(probs) + ". Fix them.", max_tokens=24000)
                art = self.n._calibrate(art, frame, "report", sys, user, source, max_tokens=24000, task="research_write")
                art = _spaced(art)
            probs = check_report(art, int(c.get("min_chars", 4000)) if not is_mock() else 0)
            chars = sum(len(str(x)) for sec in art.get("sections") or [] for x in sec.get("paragraphs") or [])
            r.update(st, state="warn" if probs else "ok", desc=f"{chars:,} 字、{len(art.get('sections') or [])} 節" + (f"；{'；'.join(probs)}" if probs else ""))
            if probs and not is_mock():
                raise ValueError("; ".join(probs))
            art["sources"] = pack.sources
            art["agent"] = self.key
            art["question"] = plan.get("question")
            pub = c.get("autonomy") == "publish"
            day = now_local().date()
            cand = {"kind": "report", "title": art["title"], "url": f"midea:research:{self.key}:{int(time.time())}", "source": name}
            if pub and (art.get("quality") or {}).get("ok") is False:
                pub = False                                      # 審稿沒過：送你看過
            m = self.n.publish(day, cand, "report", art, {}, rank=90, status="live" if pub else "draft")
            r.step("發布" if pub else "送你看過", "直接發布（發布後可撤回）" if pub else "放進「需要你」；沒有人反對就自動發布")
            covers = self.n.make_covers([m["slug"]])
            r.step("封面", "完成" if covers else "GPU 不足，之後每 30 分鐘再試", "ok" if covers else "warn")
            r.summary = f"《{_clean(art['title'])}》{chars:,} 字 · " + ("已發布" if pub else "等你看過")
            return {"slug": m["slug"], "title": art["title"], "chars": chars, "sources": len(pack.sources), "status": "live" if pub else "draft"}

    def gather(self, plan: dict, week: list):
        from . import news_research as R
        from .news import _strip, is_mock
        p = R.Pack(budget=40000)
        rel = [w for w in week if w["slug"] in (plan.get("related") or [])] or week[:3]
        for w in rel[:6]:
            body = json.loads(w["body"])
            text = w["dek"] + "\n" + "\n".join(str(x) for sec in body.get("sections") or [] for x in (sec.get("paragraphs") or [])[:2])
            p.add(f"Midea 報導《{w['title']}》", text, f"/news/{w['slug']}", limit=2500)
            if is_mock():
                continue
            for src in json.loads(w["sources"])[:2]:
                u = src.get("url") or ""
                if u.startswith("http") and "github.com" not in u:
                    try:
                        p.add(src.get("source") or u, _strip(R._get(u).text), u, limit=3000)
                    except Exception:  # noqa: BLE001
                        pass
        if is_mock():
            return p
        for q in (plan.get("queries") or [])[:4]:
            try:
                j = R._get("https://hn.algolia.com/api/v1/search?tags=story&query=" + quote(q)).json()
                for h in sorted(j.get("hits", []), key=lambda h: -(h.get("points") or 0))[:3]:
                    if h.get("url") and not any(s_["url"] == h["url"] for s_ in p.sources):
                        try:
                            p.add(h["url"].split("/")[2], f"{h.get('title')}\n" + _strip(R._get(h["url"]).text), h["url"], limit=3000)
                        except Exception:  # noqa: BLE001
                            continue
            except Exception as e:  # noqa: BLE001
                log.info("hn %s: %s", q, e)
            try:
                from xml.etree import ElementTree as ET
                xml = R._get("https://export.arxiv.org/api/query?max_results=3&search_query=all:" + quote(q)).text
                ns = {"a": "http://www.w3.org/2005/Atom"}
                for e in ET.fromstring(xml).findall("a:entry", ns):
                    aid = (e.findtext("a:id", namespaces=ns) or "").rsplit("/", 1)[-1]
                    t = re.sub(r"\s+", " ", e.findtext("a:title", namespaces=ns) or "")
                    p.add(f"arXiv {aid}", t + "\n" + re.sub(r"\s+", " ", e.findtext("a:summary", namespaces=ns) or ""), f"https://arxiv.org/abs/{aid}", limit=2000)
            except Exception as e:  # noqa: BLE001
                log.info("arxiv %s: %s", q, e)
        return p


def check_report(art: dict, min_chars: int) -> list[str]:
    p = []
    secs = [x for x in (art.get("sections") or []) if isinstance(x, dict) and x.get("heading") and x.get("paragraphs")]
    if not art.get("title") or not art.get("dek"):
        p.append("missing title or dek")
    if len(secs) < (6 if min_chars else 3):
        p.append("needs at least 6 sections")
    chars = sum(len(str(t)) for x in secs for t in x["paragraphs"])
    if chars < min_chars:
        p.append(f"too short: {chars} characters, needs at least {min_chars}")
    cites = len(re.findall(r"\[\d+\]", json.dumps(secs, ensure_ascii=False)))
    if min_chars and cites < 12:
        p.append(f"only {cites} citations; cite the SOURCE parts in every factual paragraph")
    return p


def _mock_report(plan: dict) -> dict:
    secs = [{"heading": h, "paragraphs": [f"（示範資料）{plan['question']} 這一節整理{h}的重點 [1]。", "正式版由研究員依至少 12 個來源寫成 [2]。"]}
            for h in ("問題與背景", "目前的做法", "證據與數字", "風險", "還不知道的事", "接下來看什麼")]
    return {"title": f"專題：{plan['theme']}", "dek": plan["question"], "points": ["示範重點一 [1]", "示範重點二 [2]", "示範重點三 [1]"],
            "sections": secs, "follow": ["下一步會怎麼發展？"], "why": "示範資料", "tags": ["研究"],
            "cover_prompt": "a quiet library desk with glowing threads connecting documents"}


def assign_news(newsroom, text: str) -> dict:
    """晨報記者「交代一件事」: write one report on a topic or URL now (template by the usual rules)."""
    from collections import Counter
    from .news import _clean, choose_template, is_mock
    text = text.strip()
    url = re.search(r"https?://\S+", text)
    c = {"kind": "repo" if url and "github.com" in url.group(0) else ("paper" if url and "arxiv.org" in url.group(0) else "news"),
         "title": text[:120], "url": url.group(0) if url else f"midea:assign:{int(time.time())}", "summary": text, "source": "管理者交代",
         "must": True}
    if c["kind"] == "repo":
        m = re.search(r"github\.com/([^/\s]+/[^/\s#?]+)", c["url"])
        if m:
            c["repo"] = {"name": m.group(1).removesuffix(".git")}
    if not url:
        c["text"] = text
    with AG.run("news", f"交代的報導：{text[:24]}") as r:
        st = r.step("研究與寫稿", "整理資料、撰寫深度分析", "run")
        pick = newsroom.pick([c], 1)[0] if not is_mock() else {"fit": {"brief": 0.9}}
        t = choose_template(pick.get("fit") or {}, c["kind"], Counter(), {}, newsroom.rng)
        art = newsroom.write(c, t, "", pick.get("query"))
        day = now_local().date()
        m = newsroom.publish(day, c, t, art, pick.get("fit") or {}, rank=newsroom._next_rank(day))
        r.update(st, state="ok", desc=f"《{_clean(art['title'])}》· {t}")
        newsroom.make_covers([m["slug"]])
        r.summary = f"《{_clean(art['title'])}》"
        return m
