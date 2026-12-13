from collections import Counter
from urllib.parse import unquote

import pytest

from app.services.decision_router import explicit_story_interaction
from scripts import ancient_200 as game
from scripts import enterprise_1992_live as trial


def test_all_300_scripts_are_distinct_and_do_not_answer_memory_probes(monkeypatch):
    for key in ("OFFER","QUESTIONS","CHAPTERS"):
        monkeypatch.setattr(game,key,getattr(trial,key))
    lines=[game.speech(i,"合伙人",0) for i in range(1,301)]
    assert len(set(lines))==300
    assert all(explicit_story_interaction(line) for line in lines)
    for n in trial.PROBES:
        assert all(term not in lines[n-1] for term in ("潮尺","三箱","七日","五箱","十日"))


def test_reads_scoped_organization_and_pool_without_inventing_commands(monkeypatch):
    def get(client,path):
        if "focus" not in path:
            return {"revision":7,"actions":[]}
        if "organization:workshop" in unquote(path):
            return {"revision":7,"actions":[{"command":"组织 workshop 会议"}]}
        assert "rights:capital" in unquote(path)
        return {"revision":7,"actions":[{"command":"权益 同意 capital issue character:hero"}]}
    monkeypatch.setattr(game.audit,"get",get)
    targets={"organizations":[{"id":"workshop"}],"pools":[{"id":"capital"}]}
    menu={"revision":7,"actions":[{"command":"权益 查看"}],"institution_targets":targets}
    assert [trial.category(x) for x in trial.candidates(None,"/save",7,menu)]==["meeting","rights"]
    with pytest.raises(RuntimeError,match="stale"):
        trial.candidates(None,"/save",8,menu)


def test_formation_never_guesses_an_organization(monkeypatch):
    def menu(*args):
        return {"forms":[{"organization":"workshop","kinds":["organization"]}]}
    monkeypatch.setattr(trial,"read_ui",menu)
    lane,label,body=trial.plan(None,"/save",{},{"lanes":Counter()},46,"同事",0)
    assert lane=="formation" and body=={"player_action":"组织演化 创建 workshop organization 潮汐贸易社"}
