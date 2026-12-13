from app.services.decision_router import explicit_story_interaction
from scripts import ancient_200, ming_150


def test_fifteen_chapters_supply_150_unique_moves_and_hide_recall_answers(monkeypatch):
    for name in ("CHAPTERS", "OFFER", "QUESTIONS"):
        monkeypatch.setattr(ancient_200, name, getattr(ming_150, name))
    lines = [ancient_200.speech(n, "户部核饷官", 0) for n in range(1, 151)]
    assert len(set(lines)) == len(lines) == ming_150.TARGET
    assert all(explicit_story_interaction(s) and "等待" not in s for s in lines)
    for n in ming_150.QUESTIONS:
        assert all(x not in lines[n - 1] for x in ("残灯", "三仓", "十日", "两仓", "六日"))
    assert "崇祯十四年" in ming_150.WORLD and "2026年" in ming_150.WORLD


def test_exact_ui_native_meeting_or_real_fallback(monkeypatch):
    get = lambda *a: {"revision": 27, "actions": [{"command": "组织 court 会议", "label": "召开廷议"}]}
    monkeypatch.setattr(ancient_200.audit, "get", get)
    c = ancient_200.new_coverage()
    assert ming_150.plan(None, "", {}, c, 28, "核饷官", 0) == (
        "meeting", "召开廷议", {"player_action": "组织 court 会议"}
    )
    monkeypatch.setattr(ancient_200.audit, "get", lambda *a: {"revision": 27, "actions": []})
    monkeypatch.setattr(ming_150, "BASE_PLAN", lambda *a: "actual fallback")
    assert ming_150.plan(None, "", {}, c, 28, "核饷官", 0) == "actual fallback"
    assert c["unavailable"] == [[28, "no_meeting_offered"]]
