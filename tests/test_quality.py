"""內容品質校正：敘事框架、文字校正、逐段審稿與沒過時送人看。"""
import json

from tests.test_site import H, site  # noqa: F401  (fixture)


def test_money_and_lint():
    from midea.site import news_quality as Q
    assert Q.fix_money("估值 $30 billion，以 US$7.5 billion 收購") == "估值 300 億美元，以 75 億美元收購"
    assert Q.fix_money("另募 $250 million、市值 $2 trillion") == "另募 2.5 億美元、市值 2 兆美元"
    good = {"sections": [{"heading": "發生了什麼", "point": "重點", "paragraphs": ["第一段說明這件事的來龍去脈與關鍵數字。"]}],
            "use": {"do": ["檢查流程", "加入追蹤清單"]}}
    assert Q.lint(good) == []
    bad = {"sections": [{"heading": "a", "paragraphs": ["这件事情的来龙去脉需要更多的说明与查证才能确定。",
                                                      "這件事情的發展方向還需要更多來源與時間才能夠確認清楚。這件事情的發展方向還需要更多來源與時間才能夠確認清楚。"]}],
           "use": {"do": ["只有一件"]}}
    probs = " ".join(Q.lint(bad))
    assert "簡體字" in probs and "兩次" in probs and "point" in probs and "讀完你可以" in probs


def test_calibrate_rewrites_once_with_critic_notes(site):
    c, m = site
    n = m.st().news
    from midea.site import news_quality as Q
    calls = []
    frame = Q.mock_frame("測試")
    weak = {"title": "t", "dek": "d", "points": ["a"], "paragraphs": ["b"], "sections": [
        {"heading": h, "point": "p", "paragraphs": [f"第{h}節的分析內容，" + "".join(f"第 {k} 個觀察說明不同的面向。" for k in range(60))]}
        for h in ("一", "二", "三")], "use": {"do": ["x", "y"]}}
    fixed = json.loads(json.dumps(weak))

    def ask(task, system, user, max_tokens=0):
        calls.append(task)
        if task == "news_critic":
            ok = calls.count("news_critic") > 1
            return {"sections": [{"i": 1, "delivers": ok, "issue": "" if ok else "只重複前一節"}], "filler": [], "overclaim": [],
                    "reader_can_act": True, "notes": [] if ok else ["第二節改寫成成本比較"]}
        assert "第二節改寫成成本比較" in user and "只重複前一節" in user
        return fixed
    import midea.site.news as N
    orig = N._ask
    N._ask = ask
    try:
        out = n._calibrate(weak, frame, "brief", "sys", "user", "source")
    finally:
        N._ask = orig
    assert calls == ["news_critic", "news_write", "news_critic"]
    assert out["quality"]["ok"] and out["frame"]["question"] == frame["question"]


def test_failed_quality_goes_to_inbox_not_live(site):
    c, m = site
    s = m.st()
    n = s.news
    from datetime import date
    art = {"title": "沒通過審稿的報導", "dek": "d", "points": ["a"], "paragraphs": ["b"],
           "sections": [{"heading": "一", "paragraphs": ["內容" * 400]}] * 3, "sources": [{"url": "https://a.example/x", "source": "A"}],
           "quality": {"ok": False, "critic_ok": False, "lint": [], "problems": ["第 2 節沒有傳遞重點"]}, "frame": {"question": "q"}}
    out = n.publish(date(2026, 12, 1), {"kind": "news", "title": "x", "url": "https://a.example/x"}, "brief", art, {}, rank=0)
    assert out["status"] == "draft"                                        # 晨報記者預設直接上架，但審稿沒過就送人看
    item = next(i for i in s.agents.inbox() if i["id"] == f"draft:{out['slug']}")
    assert item["auto_at"] is None and any(not ch["ok"] and "審稿" in ch["text"] for ch in item["checks"])
    n.run_daily(date(2026, 11, 9))
    live = n.today()["articles"]
    a = c.get(f"/api/public/v1/news/{live[0]['slug']}").json()
    assert a["body"]["use"]["do"] and a["body"]["frame"]["question"] and "quality" not in a["body"]
    assert all(sec.get("point") for sec in a["body"]["sections"])
