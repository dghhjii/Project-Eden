import pytest
from app.services.decision_router import explicit_story_interaction
from scripts import ancient_200, ming_30


def test_actual_player_script_has_distinct_inputs_and_no_wait_or_probe_answer(monkeypatch):
    for attr in ("CHAPTERS","OFFER","QUESTIONS"):
        monkeypatch.setattr(ancient_200,attr,getattr(ming_30,attr))
    lines=[ancient_200.speech(i,"户部核饷官",0) for i in range(1,31)]
    assert len(set(lines))==30
    assert all(explicit_story_interaction(s) and "等待" not in s for s in lines)
    for n in ming_30.QUESTIONS:
        assert all(x not in lines[n-1] for x in ("残灯","三仓","十日"))


def test_scoped_native_menu_uses_only_reviewed_visible_target(monkeypatch):
    calls=[]
    def menu(c,path):
        calls.append(path)
        if "focus" in path:
            return {"revision":7,"actions":[{"label":"召开廷议","command":"组织 court 会议"}]}
        return {"revision":7,"actions":[],"institution_targets":{"organizations":[{"id":"court"}]}}
    monkeypatch.setattr(ming_30.game.audit,"get",menu)
    assert ming_30.plan(None,"/save",{},{"lanes":{"meeting":0}},8,"某官",0)==(
        "meeting","召开廷议",{"player_action":"组织 court 会议"})
    assert len(calls)==2 and calls[-1].endswith("focus=organization%3Acourt")
    with pytest.raises(RuntimeError,match="out-of-date"):
        ming_30.meeting_option(None,"/save",6)
