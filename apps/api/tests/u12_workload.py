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
