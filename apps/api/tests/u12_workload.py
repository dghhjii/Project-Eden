"""Explicit U12 saved-API workload. Run in a fresh pytest process:
python -m pytest -q -s tests/u12_workload.py

Fixed 100 accepted reviewed production-composition turns with SQLite audit
and reload. Targets pinned before execution: <=300 s, >=1/3 turn/s,
<=768 MiB peak process resident/working set. These are provisional Windows
reference engineering targets, not measured results or claims about all worlds.
"""
import json
import platform
import sys
from time import perf_counter

from fastapi.testclient import TestClient

from app import main as main_module
from app.repositories.sessions import get_session
from app.repositories.composition_audits import read_composition_audit
from app.services.ure_composition_checkpoint import MAX_ACTIVITIES, decode_activities
from test_ure2_u10_long_run_cursor import _reviewed_single_step
from test_ure2_u10_composition_complete import _wire
from test_world_review_lifecycle import api  # noqa: F401

TURNS = 100
MAX_SECONDS = 300.0
MAX_PEAK_BYTES = 768 * 1024 * 1024


def peak_bytes():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (key, ctypes.c_size_t) for key in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE,
                                              ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return counters.PeakWorkingSetSize
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def absolute(state):
    return (state.day_index - 1) * 1440 + state.minute_of_day


def test_100_turn_reviewed_saved_workload(api, monkeypatch):
    monkeypatch.setenv("EDEN_BUDGET_ENABLED", "false")
    saved = _reviewed_single_step(api, monkeypatch)
    sid = saved["session_id"]
    _wire(monkeypatch)
    before = get_session(sid)["world_state"]
    client = TestClient(main_module.app)
    start = perf_counter()
    for index in range(1, TURNS + 1):
        response = client.post(f"/api/sessions/{sid}/turns", json={
            "player_action": "Bench plan", "request_id": f"u12-workload-{index:03d}"})
        assert response.status_code == 200, (index, response.text)
        body = response.json()
        assert body["world_state"]["turn_index"] == index
        assert not body["state_warnings"], (index, body["state_warnings"])
    after = get_session(sid)["world_state"]
    assert after.model_dump(mode="json") == body["world_state"]
    old = before.entity_attributes["character:lyra"]
    new = after.entity_attributes["character:lyra"]
    assert new["ore"] == old["ore"] - 2 * TURNS
    assert new["iron"] == old["iron"] + TURNS
    assert absolute(after) - absolute(before) == TURNS
    entries = decode_activities(after)
    assert 1 <= len(entries) <= MAX_ACTIVITIES and all(entry.completed for entry in entries.values())
    for index in (1, TURNS // 2, TURNS):
        audit = read_composition_audit(sid, index)
        assert audit is not None and audit.elapsed_minutes == 1 and audit.status == "completed"
    elapsed = perf_counter() - start
    peak = peak_bytes()
    report = {
        "workload": "u12-reviewed-saved-production-v1", "turns": TURNS,
        "platform": platform.platform(), "machine": platform.machine(),
        "processor": platform.processor(), "python": sys.version,
        "seconds": elapsed, "turns_per_second": TURNS / elapsed,
        "peak_process_bytes": peak, "max_seconds": MAX_SECONDS,
        "max_peak_process_bytes": MAX_PEAK_BYTES,
    }
    print(json.dumps(report, ensure_ascii=False), flush=True)
    assert elapsed <= MAX_SECONDS, report
    assert peak <= MAX_PEAK_BYTES, report


def test_100_turn_reviewed_mixed_factory_workload(api, monkeypatch, tmp_path):
    """Separate fixed workload: 300 solver stages over 100 real saved turns.

    Same predeclared provisional resource targets as the single-stage workload.
    Time includes API settlement, readback and audit verification of all turns;
    backup/restore is checked and timed separately. No replenishment or provider.
    """
    from app.database import create_database_backup, restore_database_backup
    from app.schemas import WorldState
    from app.services.ure_progress_checkpoint import decode_checkpoints
    from test_ure2_u12_multi_production import reviewed_factory, factory_expected

    saved = reviewed_factory(api, monkeypatch, long_run=True)
    sid = saved["session_id"]
    _wire(monkeypatch)
    before = get_session(sid)["world_state"]
    client = TestClient(main_module.app)
    audit_ids = set()
    progress_attempts = set()
    project_identity = None
    world = get_session(sid)["world"]
    start = perf_counter()
    for index in range(1, TURNS + 1):
        response = client.post(f"/api/sessions/{sid}/turns", json={
            "player_action": "Run factory", "request_id": f"u12-mixed-{index:03d}"})
        assert response.status_code == 200, (index, response.text)
        body = response.json()
        after = WorldState.model_validate(body["world_state"])
        assert after.turn_index == before.turn_index + index
        assert not body["state_warnings"], (index, body["state_warnings"])
        assert after.entity_attributes["character:lyra"] == factory_expected(before, index)
        assert absolute(after) - absolute(before) == 23 * index
        audit = read_composition_audit(sid, after.turn_index)
        assert audit and audit.status == "completed" and audit.elapsed_minutes == 23
        assert {r.operation for r in audit.receipts} == {"production", "progress", "evolution"}
        assert audit.event_id not in audit_ids
        audit_ids.add(audit.event_id)
        record, = decode_checkpoints(after.ure_progress_checkpoints_json,
                                     world_id=world.id, scope=("saved", sid))
        if project_identity is None:
            project_identity = record.identity
        assert record.identity == project_identity
        assert record.progress_witness == factory_expected(before, index)["project_progress"]
        assert record.last_attempt_id and record.last_attempt_id not in progress_attempts
        progress_attempts.add(record.last_attempt_id)
        assert get_session(sid)["world_state"] == after
    elapsed = perf_counter() - start
    entries = decode_activities(after)
    assert 1 <= len(entries) <= MAX_ACTIVITIES and all(entry.completed for entry in entries.values())
    assert len(audit_ids) == len(progress_attempts) == TURNS
    # Verify actual persisted history and duplicate identity across restore.
    restore_start = perf_counter()
    backup = create_database_backup()
    monkeypatch.setenv("EDEN_DATABASE_PATH", str(tmp_path / "mixed-restored.db"))
    assert restore_database_backup(backup) == 1
    restored = get_session(sid)
    assert restored["world_state"] == after and restored["turn_count"] == TURNS
    for index in range(1, TURNS + 1):
        audit = read_composition_audit(sid, before.turn_index + index)
        assert audit and audit.event_id in audit_ids
    duplicate = client.post(f"/api/sessions/{sid}/turns", json={
        "player_action": "Run factory", "request_id": "u12-mixed-100"})
    assert duplicate.status_code == 409
    assert get_session(sid)["world_state"] == after
    restore_elapsed = perf_counter() - restore_start
    peak = peak_bytes()
    report = {
        "workload": "u12-reviewed-mixed-factory-v1", "turns": TURNS,
        "solver_stages": 3 * TURNS,
        "platform": platform.platform(), "machine": platform.machine(),
        "processor": platform.processor(), "python": sys.version,
        "seconds": elapsed, "turns_per_second": TURNS / elapsed,
        "stages_per_second": 3 * TURNS / elapsed,
        "backup_restore_seconds": restore_elapsed,
        "peak_process_bytes": peak, "max_seconds": MAX_SECONDS,
        "max_peak_process_bytes": MAX_PEAK_BYTES,
    }
    print(json.dumps(report, ensure_ascii=False), flush=True)
    assert elapsed <= MAX_SECONDS, report
    assert peak <= MAX_PEAK_BYTES, report
