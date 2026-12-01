"""內容品質校正：先定敘事框架，再寫，寫完逐段審稿。

1. 敘事框架（plan_frame）：讀者是誰、他心裡的問題、讀完帶走的一句結論、讀完可以做的 2–3 件事，以及 4–6 節
   各自要傳遞的一件事（point）與根據的來源編號。寫稿時一節對應一個 beat，第一句就說出 point。
2. 文字校正（fix_text / lint）：美元金額改成「億美元」、簡體字、重複句。
3. 審稿（critique）：逐節判斷有沒有傳遞 point、是否有空話段落、是否把傳聞寫成事實、讀者讀完能不能行動。
   沒過就帶著審稿意見重寫一次；還是沒過，文章進「需要你」等人看（不會自動發布）。
"""
from __future__ import annotations

import json
import re
from typing import Any

FRAME_SYSTEM = (
    "You are the planning editor of Midea, a Traditional Chinese (Taiwan) news desk. BEFORE anything is written, design the "
    "narrative frame of one in-depth article from the SOURCE, so that every section carries one thing the reader needs and the "
    "reader finishes knowing what the article is FOR. Use only what the SOURCE supports.\n"
    "Return JSON: {\"reader\": \"who needs this most, concrete (例：在台灣做 AI 影片的創作者、負責 GPU 採購的工程主管)\", "
    "\"question\": \"the question in that reader's head, one sentence\", "
    "\"takeaway\": \"the one-sentence answer the article delivers\", "
    "\"use\": [\"2–3 concrete things the reader can DO or DECIDE after reading, verb first (例：在續約前先確認…、把…加進評估清單)\"], "
    "\"beats\": [{\"heading\": \"≤ 14 字\", \"point\": \"the ONE thing this section must make the reader know, as a full sentence\", "
    "\"role\": \"lede|context|evidence|disagreement|impact|action|watch\", \"parts\": [source part numbers that support it]}] (4–6, in "
    "reading order: start from the concrete moment, end with impact or action), "
    "\"avoid\": [\"claims the SOURCE cannot support, or rumours that must be labelled 據報導/尚未證實\"]}. "
    "Every beat must move from the question toward the takeaway; no two beats may carry the same point. Write in Traditional Chinese.")

FRAME_RULES = (
    "\nNARRATIVE FRAME: the user message has FRAME. Follow it: `sections` has exactly one section per FRAME beat, in order, with "
    "that heading; each section also returns `point` (the beat's point, refined, one sentence) and its FIRST sentence states that "
    "point plainly. Every paragraph must serve its section's point with evidence, explanation or consequence — drop paragraphs "
    "that repeat earlier text or say nothing new. Do not state anything listed in FRAME.avoid as fact. Also return `use`: "
    "{\"for\": FRAME.reader, \"takeaway\": one sentence, \"do\": [2–3 concrete actions, verb first]} — what the reader can do with "
    "this article. Write money as 億美元／萬美元 in Chinese (never \"$30 billion\").")

CRITIC_SYSTEM = (
    "You are the copy chief of Midea. Check one article against its narrative FRAME. For each section decide whether it actually "
    "delivers its point to the reader (not just mentions the topic). Flag filler paragraphs (repeat earlier text, generic "
    "commentary, no new fact), rumours or single-source claims written as settled fact, and whether a reader finishing the article "
    "knows what they can do with it. Be strict but fair; minor style is not an issue.\n"
    "Return JSON: {\"sections\": [{\"i\": index, \"delivers\": true|false, \"issue\": \"why not, or empty\"}], "
    "\"filler\": [\"first 20 characters of each filler paragraph\"], \"overclaim\": [\"the claim\"], "
    "\"reader_can_act\": true|false, \"notes\": [\"concrete instructions for the rewrite, in Traditional Chinese\"]}.")

# 只在簡體中文出現的常用字（不收「后、里、干、台」這類繁體也會用的字，避免誤判）
SIMPLIFIED = set("们这来说时发进门间关开见长东车红视频调过还对现经济务实动应该样认为让给报书质气网络单际术员处统区获随产构图层规划设计"
                 "变观点资讯营销钱麦优亿万两个乐习买乱亲仅从众伙会伟传伤佣侧兴军农冲决况准减几凤刘则刚创删别剧劝办务协单卖卫"
                 "厂厅历压厌县参双发变叙号叶吗听启吴吨呜员咏哟响哑团园围国图圆场块坚坏垒垦执扩扫扬扰抢护报担拟拥择挤挥损捡换据")
_USD = re.compile(r"(?:US)?\$\s?([\d.,]+)\s?(billion|million|bn|m|B|M|trillion|T)\b", re.I)


def _zh_money(v: float, unit: str) -> str:
    unit = unit.lower()
    usd = v * {"billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "m": 1e6, "trillion": 1e12, "t": 1e12}[unit]
    if usd >= 1e12:
        n, u = usd / 1e12, "兆"
    elif usd >= 1e8:
        n, u = usd / 1e8, "億"
    else:
        n, u = usd / 1e4, "萬"
    s = f"{n:,.2f}".rstrip("0").rstrip(".")
    return f"{s} {u}美元"


def fix_money(t: str) -> str:
    """$30 billion → 300 億美元；$7.5 billion → 75 億美元；$250 million → 2.5 億美元。"""
    def rep(m: re.Match) -> str:
        try:
            return _zh_money(float(m.group(1).replace(",", "")), m.group(2))
        except (ValueError, KeyError):
            return m.group(0)
    return re.sub(r"美元 (?=[\u3400-\u9fff])", "美元", _USD.sub(rep, t))


def fix_text(v: Any, key: str = "") -> Any:
    if isinstance(v, dict):
        return {k: (x if k in ("url", "type", "path", "snippet", "lang", "cover_prompt") else fix_text(x, k)) for k, x in v.items()}
    if isinstance(v, list):
        return [fix_text(x, key) for x in v]
    return fix_money(v) if isinstance(v, str) else v


def _paragraphs(art: dict) -> list[str]:
    return [str(p) for s in art.get("sections") or [] if isinstance(s, dict) for p in s.get("paragraphs") or []]


def lint(art: dict) -> list[str]:
    """Mechanical problems that a rewrite must fix."""
    text = json.dumps({k: v for k, v in art.items() if k not in ("sources", "code", "cover_prompt", "figure")}, ensure_ascii=False)
    out = []
    simp = sorted({ch for ch in text if ch in SIMPLIFIED})
    if simp:
        out.append("含簡體字：" + "、".join(simp[:8]) + "（請全部改成繁體）")
    if _USD.search(text):
        out.append("金額請寫成「億美元／萬美元」，不要寫 $… billion")
    seen, dup = set(), []
    for p in _paragraphs(art) + [str(x.get("text") or "") for x in art.get("steps") or [] if isinstance(x, dict)]:
        for s in re.split(r"[。！？]", re.sub(r"\[\d+\]", "", p)):
            k = re.sub(r"\s", "", s)[:24]
            if len(k) >= 18:
                if k in seen:
                    dup.append(s.strip()[:24])
                seen.add(k)
    if dup:
        out.append("同一句話出現兩次：" + "；".join(dup[:3]))
    secs = [s for s in art.get("sections") or [] if isinstance(s, dict)]
    if secs and sum(1 for s in secs if str(s.get("point") or "").strip()) < len(secs):
        out.append("每一節都要有 point（這一節要讓讀者知道的一件事）")
    use = art.get("use") or {}
    if not (isinstance(use, dict) and len([d for d in use.get("do") or [] if str(d).strip()]) >= 2):
        out.append("缺少「讀完你可以」：至少 2 件讀者可以做的事")
    return out


def source_domains(sources: list[dict]) -> int:
    from urllib.parse import urlparse
    return len({urlparse(str(s.get("url") or "")).netloc.removeprefix("www.") for s in sources or [] if s.get("url")})


def plan_frame(ask, kind: str, title: str, angle: str, source: str, note: str = "") -> dict:
    payload = {"kind": kind, "title": title, "angle": angle, "SOURCE": source}
    if note:
        payload["EDITOR_NOTE"] = note
    f = ask("news_frame", FRAME_SYSTEM, json.dumps(payload, ensure_ascii=False), max_tokens=3000)
    beats = [b for b in (f.get("beats") or []) if isinstance(b, dict) and b.get("heading") and b.get("point")]
    if len(beats) < 3:
        raise ValueError("敘事框架少於 3 節")
    f["beats"] = beats[:6]
    return f


def critique(ask, frame: dict, art: dict) -> dict:
    secs = [{"i": i, "heading": s.get("heading"), "point": s.get("point"), "paragraphs": s.get("paragraphs")}
            for i, s in enumerate(art.get("sections") or []) if isinstance(s, dict)]
    user = json.dumps({"FRAME": {k: frame.get(k) for k in ("reader", "question", "takeaway", "use", "beats", "avoid")},
                       "title": art.get("title"), "dek": art.get("dek"), "use": art.get("use"), "sections": secs}, ensure_ascii=False)
    c = ask("news_critic", CRITIC_SYSTEM, user, max_tokens=3000)
    weak = [s for s in c.get("sections") or [] if isinstance(s, dict) and s.get("delivers") is False]
    problems = [f"第 {int(s.get('i', 0)) + 1} 節沒有傳遞重點：{s.get('issue') or ''}" for s in weak]
    problems += [f"空話段落：{x}" for x in (c.get("filler") or [])[:3]]
    problems += [f"把未證實的說法寫成事實：{x}" for x in (c.get("overclaim") or [])[:3]]
    if c.get("reader_can_act") is False:
        problems.append("讀者讀完不知道能做什麼：結尾要回到「讀完你可以」")
    return {"ok": not problems, "problems": problems, "notes": [str(n) for n in (c.get("notes") or [])][:6]}


def checks(art: dict, sources: list[dict] | None = None) -> list[dict]:
    """Shown with drafts in 「需要你」 and kept on the article: what the desk checked."""
    q = art.get("quality") or {}
    secs = [s for s in art.get("sections") or [] if isinstance(s, dict)]
    out = [{"ok": bool(art.get("frame")), "text": "有敘事框架：" + str((art.get("frame") or {}).get("question") or "—")},
           {"ok": q.get("critic_ok", True), "text": "逐段審稿通過" if q.get("critic_ok", True) else "審稿未過：" + "；".join(q.get("problems") or [])[:120]},
           {"ok": not q.get("lint"), "text": "文字校正通過" if not q.get("lint") else "；".join(q["lint"])[:120]},
           {"ok": len(secs) >= 3, "text": f"{sum(len(str(p)) for s in secs for p in s.get('paragraphs') or []):,} 字、{len(secs)} 節"}]
    if sources is not None:
        d = source_domains(sources)
        out.append({"ok": len(sources) >= 2, "text": f"{len(sources)} 個來源、{d} 個網站" + ("（只有一個網站，觀點可能單一）" if d < 2 else "")})
    return out


def mock_frame(title: str) -> dict:
    return {"reader": "關心 AI 影片製作的創作者", "question": f"{title}，對我有什麼影響？", "takeaway": "先看清楚改變了什麼，再決定要不要跟進。",
            "use": ["檢查你的製作流程是否受影響", "把這件事加進下週要追蹤的清單"],
            "beats": [{"heading": "發生了什麼", "point": "這件事的關鍵數字與時間點。", "role": "lede", "parts": [1]},
                      {"heading": "為什麼會這樣", "point": "促成這件事的原因。", "role": "context", "parts": [1]},
                      {"heading": "影響誰", "point": "受影響的人與程度。", "role": "impact", "parts": [1]},
                      {"heading": "你可以怎麼做", "point": "讀者接下來可以採取的行動。", "role": "action", "parts": [1]}], "avoid": []}
