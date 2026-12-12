"""Evidence classifier tests issue no provider requests."""
from scripts.f10_turn_evidence import classify_saved


def saved(revision=4, word="known"):
    return {"session_id":"synthetic","world_id":"fixture","world":{},"world_state":{"turn_index":revision},"turn_count":revision,
            "history":[word],"current_turn":{"narration":word}}


def payload(s, status, **extra):
    return {"session_id":s["session_id"],"execution_status":status,"world_state":s["world_state"],
            "turn":s["current_turn"],"turn_index":s["turn_count"],**extra}


def test_preview_and_technical_failure_are_not_accepted():
    before=saved()
    assert classify_saved(before,before,200,payload(before,"read_only")).kind=="read_only"
    assert classify_saved(before,before,200,payload(before,"preview")).kind=="preview"
    assert classify_saved(before,before,200,payload(before,"accepted")).kind=="invalid"
    assert classify_saved(before,before,409).kind=="rejected"
    assert classify_saved(before,before,500).kind=="unknown"


def test_accepted_only_when_persisted_successor_matches():
    before,after=saved(),saved(5,"new")
    assert classify_saved(before,after,200,payload(after,"accepted")).kind=="committed"
    assert classify_saved(before,after,200,payload(after,"read_only")).kind=="invalid"
    assert classify_saved(before,after,200,payload(after,"accepted")|{"turn":{"narration":"forged"}}).kind=="invalid"
    assert classify_saved(before,after,409).kind=="unknown"


def test_rewinds_and_anchors_are_separate_not_committed_or_queries():
    before,after=saved(),saved(2,"earlier")
    assert classify_saved(before,after,200,payload(after,"accepted",rewind_history=after["history"]),timeline=True).kind=="timeline"
    assert classify_saved(before,before,200,payload(before,"accepted",rewind_history=before["history"]),timeline=True).kind=="timeline"
    assert classify_saved(before,before,200,payload(before,"accepted",rewind_history=before["history"])).kind=="invalid"


def test_story_archive_retains_full_prose_but_not_unapproved_data(tmp_path):
    import json
    from scripts.f10_turn_evidence import append_story_record, story_record
    name="合成用例"
    content="连续剧情完整保留。"*100
    turn={"chapter":"开篇","narration":content,"speaker_name":"云","speaker_role":"朋友","dialogue":"看。",
          "choices":[{"id":"look","label":"观察","secret":"not-exported"}],"raw_provider":"not-exported"}
    path=tmp_path/"story.jsonl"
    append_story_record(path,story_record(name,"opening",0,turn))
    append_story_record(path,story_record(name,"read_only",0,turn,player_input="观察"))
    rows=[json.loads(line) for line in path.read_text().splitlines()]
    assert [r["kind"] for r in rows]==["opening","read_only"]
    assert all(r["narration"]==content for r in rows)
    assert rows[1]["player_input"]=="观察"
    assert all(r["choices"]==[{"id":"look","label":"观察"}] for r in rows)
    assert "not-exported" not in path.read_text()



def test_wrong_save_or_target_cannot_pass():
    from scripts.f10_turn_evidence import matching_confirmation, natural_input
    before=saved()
    assert classify_saved(before,before,200,payload(before,"read_only")|{"session_id":"wrong"}).kind=="invalid"
    assert classify_saved(before,before|{"world":{"modified":True}},200,payload(before,"read_only")).kind=="invalid"
    expected={"label":"拜访","minutes":15,"target":{"name":"甲","character_id":"a"},
              "selection":{"action_id":"visit","revision":4,"option_id":"old"}}
    genuine=expected|{"selection":{"action_id":"visit","revision":4,"option_id":"new"}}
    assert "对象「甲」" in natural_input(expected)
    assert matching_confirmation({"confirmation_option":genuine},expected,4)==genuine["selection"]
    wrong=genuine|{"target":{"name":"乙","character_id":"b"}}
    assert matching_confirmation({"confirmation_option":wrong},expected,4) is None
    assert matching_confirmation({"confirmation_option":genuine},expected,5) is None



def test_driver_does_not_spend_on_narrative_in_place_of_missing_rule(monkeypatch):
    from scripts import f10_real_player as runner
    sample=saved()
    sample["world_state"].update(day_index=1,minute_of_day=480)
    def read(_,path):
        if path.endswith("/action-options?page=0"):
            return {"revision":4,"options":[]}
        if "ui-" in path:
            return {"revision":4,"actions":[], "locations":[]}
        return sample
    monkeypatch.setattr(runner,"get",read)
    monkeypatch.setattr(runner,"save",lambda: None)
    monkeypatch.setenv("EDEN_F10_STORY_PATH","")
    class NoSubmit:
        def post(self,*args,**kwargs):
            raise AssertionError("do not submit a substitute prompt")
    result={"case":"synthetic","turns":[]}
    runner.play(NoSubmit(),"synthetic",result,2)
    assert result["uncovered"]==2 and result["committed"]==0 and result["status"]=="findings"



def test_move_needs_the_expected_destination_and_canonical_event():
    from scripts.f10_turn_evidence import has_move_receipt
    s=saved(5)
    s["world"]={"protagonist_name":"甲","world_bible":{"characters":[{"name":"甲","id":"hero"}]}}
    s["world_state"].update(current_location_id="hall",events=[{"id":"turn-5-ui-action-5","location_id":"hall",
                                                              "turn_index":5,"participant_character_ids":["hero"]}])
    assert has_move_receipt(s,"界面行动 4 移动 hall")
    assert not has_move_receipt(s,"界面行动 4 移动 other")
    s["world_state"]["events"][0]["id"]="ui-action-4"
    assert not has_move_receipt(s,"界面行动 4 移动 hall")
