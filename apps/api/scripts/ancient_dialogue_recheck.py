"""One 20-turn real-provider recheck of the ancient dialogue correction.

Replays exactly the first twenty player plans from the earlier campaign,
on a freshly generated synthetic world. Prior evidence is kept outside Git.
"""

import json

from scripts import ancient_200 as trial

TARGET = 20


def configure_smoke():
    trial.TARGET = TARGET
    trial.MAX_ATTEMPTS = 27
    trial.MAX_CALLS = 65
    trial.SECONDS = 720
    trial.LIMIT = 0.40
    base_play = trial.play
    base_new_case = trial.new_case
    base_guard = trial.FiniteGuard

    def short_play(client, sid, result, coverage, deadline, *, target=TARGET):
        if target != TARGET:
            raise ValueError("fixed recheck scope")
        return base_play(client, sid, result, coverage, deadline, target=TARGET)

    def short_case():
        return {**base_new_case(), "target": TARGET, "scope": "first_20_dialogue_recheck"}

    class CueGuard(base_guard):
        async def post(self, url, *, headers=None, json=None, **kwargs):
            offset = len(trial.audit.CALLS)
            try:
                return await super().post(url, headers=headers, json=json, **kwargs)
            finally:
                if len(trial.audit.CALLS) > offset and url.endswith("/chat/completions"):
                    self.record_cue(json, offset)

        @staticmethod
        def record_cue(body, index):
            row = trial.audit.CALLS[index]
            if row.get("task_type") != "story_turn":
                return
            try:
                data = json.loads(body["messages"][-1]["content"])
            except (ValueError, KeyError, TypeError, IndexError):
                return
            row["pacing_cue_sent"] = bool(data.get("dialogue_pacing_guidance"))

    trial.play, trial.new_case, trial.FiniteGuard = short_play, short_case, CueGuard


if __name__ == "__main__":
    configure_smoke()
    raise SystemExit(trial.main())
