"""Opt in to an already-admitted story seam in tests of downstream F3/F7."""
from app import main
from app.services.decision_router import ActionRoute


def admit_fixture_story(monkeypatch, matches):
    """Do not alter unrelated routes or call a real provider."""
    original = main.route_player_action

    async def route(request, *, runtime_metadata=None):
        if matches(request.player_action):
            return ActionRoute(
                "deepseek", "no_unambiguous_local_rule", disposition="display",
            )
        return await original(request, runtime_metadata=runtime_metadata)

    monkeypatch.setattr(main, "route_player_action", route)
