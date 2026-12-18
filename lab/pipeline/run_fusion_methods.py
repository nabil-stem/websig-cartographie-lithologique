"""Recalage + fusion of a real site with one 10 m method, through the application's API routes.

Same code path as the application (Celery eager, in-process). Records wall time, the process's
peak memory (Windows PeakWorkingSetSize, so one process per method) and the fusion report;
results are merged into the output JSON.

Usage (backend venv, from backend/):
    for m in bilinear hybrid cnmf; do python ../lab/pipeline/run_fusion_methods.py khouribga $m out.json; done
"""
import ctypes
import json
import os
import sys
import time
from ctypes import wintypes
from pathlib import Path

os.environ.setdefault("WEBSIG_CELERY_BROKER_URL", "memory://")
os.environ.setdefault("WEBSIG_CELERY_RESULT_BACKEND", "cache+memory://")
os.environ.setdefault("WEBSIG_CELERY_ALWAYS_EAGER", "true")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

SCENES = {
    "khouribga": ("emit_20220819T140214_khouribga-center", "s2b_20220819T110619_khouribga-center"),
    "youssoufia": ("emit_20230816T145151_youssoufia", "s2comp_20230817T113229_youssoufia"),
}


class _Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


def memory() -> tuple[int, int]:
    """(current, peak) working set of this process, bytes."""
    counters = _Counters()
    counters.cb = ctypes.sizeof(counters)
    current = ctypes.windll.kernel32.GetCurrentProcess
    current.restype = wintypes.HANDLE          # 64-bit pseudo-handle: must not be truncated
    query = ctypes.windll.psapi.GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Counters), wintypes.DWORD]
    query.restype = wintypes.BOOL
    if not query(current(), ctypes.byref(counters), counters.cb):
        raise OSError(ctypes.get_last_error())
    return counters.WorkingSetSize, counters.PeakWorkingSetSize


site, method, out = sys.argv[1], sys.argv[2], Path(sys.argv[3])
hsi, msi = SCENES[site]
results = (json.loads(out.read_text("utf-8")) if out.exists()
           else {"site": site, "hsi_scene_id": hsi, "msi_scene_id": msi, "runs": {}})
with TestClient(app) as client:
    base, _ = memory()
    started = time.time()
    r = client.post("/api/processing/coregistration", json={
        "hsi_scene_id": hsi, "msi_scene_id": msi, "params": {"sharpening": method}})
    assert r.status_code == 202, r.text
    job = r.json()["job_id"]
    status = client.get(f"/api/processing/jobs/{job}").json()
    seconds = round(time.time() - started, 1)
    assert status["state"] == "succeeded", status
    report = client.get(f"/api/processing/coregistration/{job}/report").json()
    _, peak = memory()
results["runs"][method] = {
    "job_id": job, "seconds_total": seconds, "peak_working_set_mib": round(peak / 2**20),
    "start_working_set_mib": round(base / 2**20),
    "fusion": report["fusion"], "rmse_after_m": report["rmse"]["after_m"],
}
print(method, seconds, "s, peak", round(peak / 2**20), "MiB", job, flush=True)
out.write_text(json.dumps(results, indent=1, ensure_ascii=False), "utf-8")
