from app.database import create_database_backup, restore_database_backup
from app.services import ure_recipe_preview_usage
from test_structured_actions import offline, ok, saved_fixture, world_fixture


def test_many_pure_observations_never_create_a_paid_preview_journal(offline):
    sid, _ = saved_fixture(world_fixture())
    path = "/api/sessions/" + sid
    before_resp = offline.get(path)
    before = ok(before_resp)
    view = before_resp.headers["X-Eden-View-Revision"]
    for i in range(ure_recipe_preview_usage.MAX_PENDING + 4):
        response = offline.post(path + "/turns", json={
            "player_action": "观察当前场景", "request_id": f"display-{i}",
            "expected_view_revision": view,
        })
        result = ok(response)
        assert result["execution_status"] == "read_only"
        assert result["turn_index"] == 0
        assert response.headers["X-Eden-View-Revision"] == view
    assert ok(offline.get(path)) == before
    assert not ure_recipe_preview_usage._path(sid).exists()


def test_stale_free_text_does_not_settle_and_exact_committed_retry_still_wins(offline):
    sid, _ = saved_fixture(world_fixture())
    path = "/api/sessions/" + sid
    before_resp = offline.get(path)
    before = ok(before_resp)
    view = before_resp.headers["X-Eden-View-Revision"]
    choice = ok(offline.get(path + "/action-options"))["options"][0]
    payload = {"player_action": choice["label"], "request_id": "from-tab-a",
               "expected_view_revision": view}
    committed = offline.post(path + "/turns", json=payload)
    old_view = committed.headers["X-Eden-View-Revision"]
    latest = offline.get(path)
    saved = ok(latest)
    current_view = latest.headers["X-Eden-View-Revision"]
    assert saved["turn_count"] == 1 and old_view == current_view
    assert current_view != view
    stale = offline.post(path + "/turns", json={**payload, "request_id": "from-tab-b"})
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "stale_saved_view"
    retry = offline.post(path + "/turns", json=payload)
    assert retry.status_code == 409 and retry.json()["detail"]["code"] == "request_already_committed"
    assert ok(offline.get(path)) == saved
    next_turn = offline.post(path + "/turns", json={
        **payload, "request_id": "from-tab-b", "expected_view_revision": current_view})
    assert next_turn.status_code == 200, next_turn.text
    assert ok(offline.get(path))["turn_count"] == 2


def test_restore_same_round_invalidates_previous_view(offline):
    sid, _ = saved_fixture(world_fixture())
    path = "/api/sessions/" + sid
    old = offline.get(path)
    assert restore_database_backup(create_database_backup()) == 1
    new = offline.get(path)
    assert ok(old)["turn_count"] == ok(new)["turn_count"] == 0
    assert old.headers["X-Eden-View-Revision"] != new.headers["X-Eden-View-Revision"]
    result = offline.post(path + "/turns", json={
        "player_action": "观察当前场景", "request_id": "old-view", "expected_view_revision": old.headers["X-Eden-View-Revision"],
    })
    assert result.status_code == 409 and result.json()["detail"]["code"] == "stale_saved_view"
