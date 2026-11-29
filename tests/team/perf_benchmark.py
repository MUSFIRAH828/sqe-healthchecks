import json, os, sys, time, statistics
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "hc.settings")
import django
django.setup()

from django.test import Client
from hc.api.models import Check

seed = json.loads(Path("tests/team/seed_output.json").read_text())
api_key = seed["api_key_rw"]
check = Check.objects.filter(project__code=seed["project_code"]).first()
ping_uuid = str(check.code)

def benchmark(name: str, fn, total_requests: int = 150, concurrency: int = 10):
    latencies = []
    errors = 0
    start_all = time.perf_counter()

    def worker(_):
        t0 = time.perf_counter()
        status = fn()
        dt = (time.perf_counter() - t0) * 1000.0
        return status, dt

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for status, dt in pool.map(worker, range(total_requests)):
            latencies.append(dt)
            if status >= 400:
                errors += 1

    elapsed = time.perf_counter() - start_all
    latencies.sort()
    p50 = statistics.median(latencies)
    p95 = latencies[int(0.95 * len(latencies)) - 1]
    p99 = latencies[int(0.99 * len(latencies)) - 1]
    rps = total_requests / elapsed
    err_pct = (errors / total_requests) * 100.0
    print(f"{name:<28} | Reqs: {total_requests} | RPS: {rps:6.1f} | p50: {p50:6.2f} ms | p95: {p95:6.2f} ms | p99: {p99:6.2f} ms | Err: {err_pct:.2f}%")

print("\n=== HEALTHCHECKS PERFORMANCE & LOAD BENCHMARK (10 Virtual Users) ===")
benchmark("GET /ping/<uuid>", lambda: Client().get(f"/ping/{ping_uuid}").status_code, 150, 10)
benchmark("GET /api/v3/checks/", lambda: Client().get("/api/v3/checks/", HTTP_X_API_KEY=api_key).status_code, 150, 10)
benchmark("GET /accounts/login/", lambda: Client().get("/accounts/login/").status_code, 100, 10)
