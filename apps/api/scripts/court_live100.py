"""No private transcript: report only aggregate outcomes in a disposable game."""

from scripts import dialogue_probe as probe


def play(client, result):
    from test_court_autonomy import court, g, m, c, l, p, permitted, WorldState
    from app.services.state_transition import migrate_world_state

    audit = probe.audit
    w, s, url = court()
    live = jev = contests = reloads = 0
    checkpoints = {9, 15, 21, 29, 39, 49, 59, 69, 84, 99}
    for n in range(1, 101):
        audit.phase = f"turn-{n}"
        offset = len(audit.CALLS)
        wait = dict(
            player_action=f"界面行动 {s.turn_index} 等待 15",
            director_preference="no_intervention",
        )
        ask = n in checkpoints
        topics = [
            "议事堂的公开动向",
            "最近的人事变动",
            "眼下各方的关系",
            "近来的议事结果",
        ]
        body = (
            dict(
                player_action=f"我找参议当面谈谈{topics[live%4]}，请他只说已公开的事实，不作决定。",
                director_style="natural_simulation",
            )
            if ask
            else wait
        )
        r = client.post(url, json=body)
        if r.status_code != 200:
            print("REJECTED", n, r.status_code, flush=True)
            if (
                not ask
                or client.get(url[:-6]).json()["world_state"]["turn_index"]
                != s.turn_index
            ):
                return False
            r = client.post(url, json=wait)
        if r.status_code != 200:
            return False
        data = r.json()
        calls = audit.CALLS[offset:]
        ok = data.get("model") == audit.MODELS[
            audit.BASE + "/chat/completions"
        ] and any(
            x.get("task_type") == "story_turn"
            and x.get("model_match")
            and x.get("story_shape") == "pass"
            and x.get("status") == 200
            for x in calls
        )
        route = any(
            x.get("requested_model") == audit.MODELS[audit.BASE + "/systemone"]
            and x.get("model_match")
            and x.get("status") == 200
            for x in calls
        )
        live += int(ok)
        jev += int(route)
        before = s
        s = WorldState.model_validate(data["world_state"])
        assert s.turn_index == before.turn_index + 1
        if ask:
            print(
                "LIVE",
                n,
                ok,
                route,
                "speaker",
                data["turn"]["speaker_name"] == "参议",
                flush=True,
            )
        if n % 20 == 0:
            saved = client.get(url[:-6]).json()
            assert migrate_world_state(w, saved["world_state"])[0] == s
            reloads += 1
        contests += sum(
            e.turn_index == s.turn_index and e.id.startswith(p.PREFIX) for e in s.events
        )
        if n % 20 == 0:
            print("MILESTONE", n, live, jev, contests, reloads, flush=True)
    votes = [x.status for x in g.records(s) if x.kind == "resolution"]
    social = m.records(s)
    accepted = sum(x.operation == "accept" and x.actor != "hero" for x in social)
    invites = sum(
        x.recipient == "hero" and x.operation in ("invite", "alliance_offer")
        for x in social
    )
    player = sum(
        x.actor == "hero"
        for x in [*g.records(s), *social, *l.records(s), *c.records(s)]
    )
    power = [x.influence for x in s.faction_states]
    print(
        "RESULT",
        n,
        "live",
        live,
        "jev",
        jev,
        "player",
        player,
        "votes",
        votes,
        "accepted",
        accepted,
        "invites",
        invites,
        "contests",
        contests,
        "power",
        power,
        "reloads",
        reloads,
        "worker_trade",
        permitted(w, s, "guild", "worker", "trade"),
        flush=True,
    )
    return bool(
        live
        and jev
        and not player
        and votes
        and accepted
        and contests
        and sum(power) == 100
        and reloads == 5
    )


if __name__ == "__main__":
    raise SystemExit(probe.main(play, 0.16, 40))
