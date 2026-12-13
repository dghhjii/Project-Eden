import importlib

from scripts import ancient_200 as trial
from scripts import ancient_dialogue_recheck as recheck


def test_recheck_pins_scope_before_any_live_contact(monkeypatch):
    observed = []
    for key in ("TARGET", "MAX_ATTEMPTS", "MAX_CALLS", "SECONDS", "LIMIT",
                "play", "new_case", "FiniteGuard"):
        monkeypatch.setattr(trial, key, getattr(trial, key))
    monkeypatch.setattr(trial, "play", lambda *a, **k: observed.append(k["target"]))
    calls = [{"task_type": "story_turn"}, {"task_type": "semantic_repair"}]
    monkeypatch.setattr(trial.audit, "CALLS", calls)
    importlib.reload(recheck).configure_smoke()
    assert (trial.TARGET, trial.MAX_ATTEMPTS, trial.MAX_CALLS, trial.SECONDS, trial.LIMIT) == (20, 27, 65, 720, .40)
    assert trial.new_case()["target"] == 20
    trial.play(None, None, {}, {}, 0)
    assert observed == [20]
    body = {"messages": [{"content": '{"dialogue_pacing_guidance":"unseen data"}'}]}
    trial.FiniteGuard.record_cue(body, 0)
    trial.FiniteGuard.record_cue(body, 1)
    assert calls == [{"task_type": "story_turn", "pacing_cue_sent": True}, {"task_type": "semantic_repair"}]
