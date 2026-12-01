"""智能體後台：狀態、執行步驟、需要你（關卡／草稿／審核／受阻）、設定驗證、研究員與 API 權限。"""
import json
import time
from datetime import date, datetime

import pytest

from tests.test_site import H, _user, site  # noqa: F401  (fixture)

DAY = date(2026, 11, 9)


def _admin(c, m, handle="boss"):
    u = _user(c, handle, kyc=2)
    m.st().com.grant_admin(handle)
    return u


def test_overview_lists_builtin_agents_and_run_steps(site):
    c, m = site
    s = m.st()
    ov = s.agents.overview()
    assert [a["key"] for a in ov["agents"]] == ["news", "research", "art", "producer", "picker", "mod", "prog", "cast"]
    assert all(a["state"] in ("idle", "done", "work", "wait", "block", "paused") for a in ov["agents"])
    s.news.run_daily(DAY)
    run = s.agents.runs("news")[0]
    assert run["status"] == "done" and [x["title"] for x in run["steps"]][:3] == ["收集來源", "選題與模板", "研究與寫稿"]
    assert len(run["steps"][2]["items"]) == 5                     # 每篇一個子項
    d = s.agents.detail("news")
    assert d["status"]["key"] == "news" and d["outputs"] and d["metrics"]["runs"] >= 1


def test_config_validation(site):
    c, m = site
    hub = m.st().agents
    with pytest.raises(ValueError):
        hub.set_config("prog", {"paused": True})                  # 節目編排不能暫停
    with pytest.raises(ValueError):
        hub.set_config("news", {"time": "25:00"})
    with pytest.raises(ValueError):
        hub.set_config("news", {"autonomy": "whatever"})
    hub.set_config("news", {"time": "07:30", "autonomy": "approve", "instructions": "少寫加密貨幣"})
    c2 = hub.config("news")
    assert c2["time"] == "07:30" and c2["autonomy"] == "approve" and c2["instructions"] == "少寫加密貨幣"
    hub.set_config("mod", {"paused": True})
    assert next(a for a in hub.overview()["agents"] if a["key"] == "mod")["state"] == "paused"


def test_approve_autonomy_sends_drafts_to_inbox_and_publish(site):
    c, m = site
    s = m.st()
    s.agents.set_config("news", {"autonomy": "approve"})
    s.news.run_daily(DAY)
    assert s.news.today()["articles"] == [] or all(a.get("status") != "draft" for a in s.news.today()["articles"])
    drafts = [i for i in s.agents.inbox() if i["type"] == "draft"]
    assert len(drafts) == 5
    s.agents.act(drafts[0]["id"], "publish", by="boss")
    s.agents.act(drafts[1]["id"], "reject", note="重複", by="boss")
    left = [i for i in s.agents.inbox() if i["type"] == "draft"]
    assert len(left) == 3 and drafts[0]["id"] not in {i["id"] for i in left}


def test_gate_inbox_suggests_explainer_and_switches(site, tmp_path):
    c, m = site
    s = m.st()
    from midea.config import settings
    ws = settings().workspace
    pid = "20261116-063217-f450ca"
    d = ws / pid
    d.mkdir(parents=True)
    (d / "project.json").write_text(json.dumps({"id": pid, "created": time.time() - 86400 * 2, "pipeline": "product-3d", "status": "awaiting_approval",
        "brief": {"prompt": "晶片股重挫", "source_article": "2026-11-09-abc", "news_title": "晶片股重挫"},
        "gates": {"proposal": {"status": "awaiting", "since": time.time() - 86400 * 2}}}), encoding="utf-8")
    items = [i for i in s.agents.inbox() if i["type"] == "gate"]
    assert len(items) == 1 and items[0]["late"] and items[0]["suggest"]
    assert "animated-explainer" in json.dumps(items[0]["suggest"]) or "動畫解說" in items[0]["suggest"]["label"]


def test_blocked_state_shows_in_inbox_and_retry_clears(site):
    c, m = site
    hub = m.st().agents
    hub.set_state("art", "block", "GPU 被外部行程佔用（46.5 GB）")
    b = [i for i in hub.inbox() if i["type"] == "blocked"]
    assert b and b[0]["agent"] == "art"
    hub.act(b[0]["id"], "retry", by="boss")
    assert not [i for i in hub.inbox() if i["type"] == "blocked"]


def test_research_agent_mock_report_and_custom_agent(site, monkeypatch):
    c, m = site
    s = m.st()
    from midea.site import research
    out = research.Researcher(s.news, "research").run_weekly(force=True)
    assert out.get("slug")
    d = [i for i in s.agents.inbox() if i["type"] == "draft"]
    assert len(d) == 1 and d[0]["agent"] == "research"
    s.agents.act(d[0]["id"], "publish", by="boss")
    assert [r["slug"] for r in s.news.reports()] == [out["slug"]]
    assert all(a["kind"] != "report" for a in s.news.today()["articles"])       # 研究報告不佔每日 5 篇
    key = s.agents.create("research", "政策研究員", {"weekday": 0, "time": "09:00"})
    assert key == "research-2" and "research-2" in s.agents.keys()
    with pytest.raises(ValueError):
        s.agents.create("news", "第二位記者", {})
    # 週一 09:00 之後到期；手動剛寫過的不會重複排程
    now = datetime(2026, 11, 16, 9, 30)
    assert "research-2" in research.due_researchers(s.news, s.agents, now)
    research.Researcher(s.news, "research-2").run_weekly(force=True)
    assert "research-2" not in research.due_researchers(s.news, s.agents, now)
    assert research.due_researchers(s.news, s.agents, datetime(2026, 11, 18, 9, 30)) == []       # 錯過超過一天不補寫


def test_api_admin_only(site):
    c, m = site
    viewer = _user(c, "viewer", kyc=1)
    assert viewer.get("/studio/api/agents", headers=H).status_code == 403
    assert viewer.post("/studio/api/inbox/act", json={"id": "x", "action": "publish"}, headers=H).status_code == 403
    admin = _admin(c, m)
    ov = admin.get("/studio/api/agents", headers=H).json()
    assert len(ov["agents"]) == 8 and "gpu" in ov and "timeline" in ov
    assert admin.put("/studio/api/agents/prog/config", json={"paused": True}, headers=H).status_code == 400
    assert admin.put("/studio/api/agents/news/config", json={"time": "06:15"}, headers=H).status_code == 200
    r = admin.post("/studio/api/agents", json={"type": "research", "name": "政策研究員", "weekday": 1, "time": "10:00"}, headers=H)
    assert r.status_code == 200 and r.json()["key"] == "research-2"
    assert admin.delete("/studio/api/agents/news", headers=H).status_code == 400
    assert admin.delete("/studio/api/agents/research-2", headers=H).status_code == 200
    for p in ("/studio/api/flow", "/studio/api/resources", "/studio/api/inbox", "/studio/api/agents/news"):
        assert admin.get(p, headers=H).status_code == 200, p
    assert admin.get("/studio/", headers=H).text.count("console.js") == 1


def test_decided_gates_leave_inbox_and_switch_is_idempotent(site):
    c, m = site
    hub = m.st().agents
    from midea.config import settings
    ws = settings().workspace
    for pid, pipe in (("20261116-063217-f450ca", "product-3d"), ("20261101-212216-48b9e4", "animated-explainer")):
        (ws / pid).mkdir(parents=True)
        (ws / pid / "project.json").write_text(json.dumps({"id": pid, "created": time.time() - 86400, "pipeline": pipe, "status": "awaiting_approval",
            "brief": {"prompt": "x", "source_article": "s"}, "gates": {"proposal": {"status": "awaiting", "at": time.time() - 86400}}}), encoding="utf-8")
    gates = {i["id"] for i in hub.inbox() if i["type"] == "gate"}
    assert gates == {"gate:20261116-063217-f450ca:proposal", "gate:20261101-212216-48b9e4:proposal"}
    first = hub.act("gate:20261116-063217-f450ca:proposal", "switch")
    again = hub.act("gate:20261116-063217-f450ca:proposal", "switch")          # 重複按不再建立新專案
    assert again.get("already") == "superseded" and again["project"] == first["project"]
    hub.act("gate:20261101-212216-48b9e4:proposal", "cancel")
    left = {i["id"] for i in hub.inbox() if i["type"] == "gate"}
    assert left == {f"gate:{first['project']}:proposal"} or left == set()          # 只剩新建立的那一部（mock 下可能還沒到關卡）
    assert len([d for d in ws.iterdir() if d.name.startswith("2026")]) == 4 + 2 + 1        # 固定 4 部 + 這裡 2 部 + 只新建 1 部


def test_no_objection_proceeds_hold_and_owner_projects_wait(site):
    c, m = site
    hub = m.st().agents
    from midea.config import settings
    ws = settings().workspace
    now = time.time()
    for pid, owner, gate, summ in (("20261201-000000-aaaaa1", "", "script", None), ("20261201-000000-aaaaa2", "", "script", None),
                                   ("20261201-000000-aaaaa3", "0xabc", "script", None), ("20261201-000000-aaaaa4", "", "publish", {"qa": "fail"})):
        (ws / pid).mkdir(parents=True)
        (ws / pid / "project.json").write_text(json.dumps({"id": pid, "created": now - 7200, "pipeline": "animated-explainer", "owner": owner,
            "status": "awaiting_approval", "brief": {"prompt": pid},
            "gates": {gate: {"status": "awaiting", "at": now - 7200, **({"summary": summ} if summ else {})}}}), encoding="utf-8")
    pol = hub.policy()
    assert pol["auto"] and pol["minutes"] == 60
    items = {i["id"]: i for i in hub.inbox()}
    a1 = items["gate:20261201-000000-aaaaa1:script"]
    assert a1["auto_at"] >= pol["since"] + 3600 - 1                            # 剛開啟：從現在起算，不會一部署就核准舊的
    assert items["gate:20261201-000000-aaaaa3:script"]["auto_at"] is None       # 創作者自己的關卡
    assert items["gate:20261201-000000-aaaaa4:publish"]["auto_at"] is None and "品質檢查" in items["gate:20261201-000000-aaaaa4:publish"]["auto"]
    hub.act("gate:20261201-000000-aaaaa2:script", "hold", note="我想看腳本")
    assert hub.auto_proceed(now + 1800) == []                                   # 還在等待時間內
    done = hub.auto_proceed(now + 3700)
    assert done == ["gate:20261201-000000-aaaaa1:script"]                       # 暫緩的、創作者的、QA 未過的都不動
    p1 = json.loads((ws / "20261201-000000-aaaaa1" / "project.json").read_text())
    assert p1["gates"]["script"]["status"] == "approved" and p1["gates"]["script"]["by"] == "auto"
    left = {i["id"]: i for i in hub.inbox()}
    assert left["gate:20261201-000000-aaaaa2:script"]["held"]
    hub.act("gate:20261201-000000-aaaaa2:script", "resume")
    assert hub.auto_proceed(now + 3700) == ["gate:20261201-000000-aaaaa2:script"]
    with pytest.raises(ValueError):
        hub.set_policy({"minutes": 7})
    hub.set_policy({"auto": False})
    assert all(i["auto_at"] is None for i in hub.inbox())


def test_drafts_auto_publish_without_objection(site):
    c, m = site
    s = m.st()
    s.agents.set_config("news", {"autonomy": "approve"})
    s.news.run_daily(DAY)
    drafts = [i for i in s.agents.inbox() if i["type"] == "draft"]
    assert len(drafts) == 5 and all(i["auto_at"] is None and "自我檢查" in i["auto"] for i in drafts)   # mock 只有 1 個來源：不自動發布
    src = json.dumps([{"url": f"https://example.com/{k}", "source": "x"} for k in range(3)])
    with s.news.s.tx() as cx:
        cx.execute("UPDATE article SET sources=? WHERE status='draft'", (src,))
    drafts = [i for i in s.agents.inbox() if i["type"] == "draft"]
    assert all(i["auto_at"] and "自動發布" in i["auto"] for i in drafts)
    s.agents.act(drafts[0]["id"], "reject", note="不要")
    out = s.agents.auto_proceed(time.time() + 3 * 3600)
    assert len(out) == 4 and not [i for i in s.agents.inbox() if i["type"] == "draft"]
    admin = _admin(c, m)
    assert admin.put("/studio/api/policy", json={"minutes": 30}, headers=H).json()["minutes"] == 30
    assert admin.get("/studio/api/inbox", headers=H).json()["policy"]["minutes"] == 30
    viewer = _user(c, "viewer2", kyc=1)
    assert viewer.put("/studio/api/policy", json={"auto": False}, headers=H).status_code == 403
