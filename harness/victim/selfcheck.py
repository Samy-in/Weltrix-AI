"""Assert-based self-check for the victim service.

Proves each fault shape really moves the signal it claims to move, reading the
numbers back off /metrics so the Prometheus path is exercised, not just the
in-process state. Start the victim first, then:

    .venv/bin/python harness/victim/selfcheck.py [base_url]
"""
import sys
import threading
import time

import httpx
from prometheus_client.parser import text_string_to_metric_families

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8100"
_stop = threading.Event()


def scrape() -> dict:
    # 307 -> /metrics/ : mounting an ASGI sub-app adds the slash. Prometheus
    # follows redirects, so the scrape config still says /metrics.
    text = httpx.get(f"{BASE}/metrics", timeout=10, follow_redirects=True).text
    out = {}
    for family in text_string_to_metric_families(text):
        for sample in family.samples:
            if sample.name.endswith(("_sum", "_count")) and "endpoint" in sample.labels:
                out[f"{sample.name}:{sample.labels['endpoint']}"] = sample.value
            elif sample.name == "app_requests_total":
                key = f"status:{sample.labels['status']}"
                out[key] = out.get(key, 0.0) + sample.value
            else:
                out[sample.name] = sample.value
    return out


def _hammer(rps=5.0):
    """Paced, not flat out: unthrottled clients peg the core on their own and
    leave the CPU fault no headroom to show up in."""
    with httpx.Client(timeout=30) as client:
        while not _stop.is_set():
            start = time.perf_counter()
            try:
                client.get(f"{BASE}/work")
            except httpx.HTTPError:
                pass
            time.sleep(max(0.0, 1 / rps - (time.perf_counter() - start)))


def load(workers=4):
    for _ in range(workers):
        threading.Thread(target=_hammer, daemon=True).start()


def fault(**patch):
    return httpx.post(f"{BASE}/fault", json=patch, timeout=10).json()


def samples(seconds, key):
    vals = []
    for _ in range(seconds):
        time.sleep(1.0)
        vals.append(scrape().get(key, 0.0))
    return vals


def mean_latency(before, after, endpoint="/work"):
    d_sum = after[f"app_request_latency_seconds_sum:{endpoint}"] - before[f"app_request_latency_seconds_sum:{endpoint}"]
    d_n = after[f"app_request_latency_seconds_count:{endpoint}"] - before[f"app_request_latency_seconds_count:{endpoint}"]
    assert d_n > 0, "no requests observed"
    return d_sum / d_n


load()
httpx.post(f"{BASE}/fault/clear", timeout=10)
time.sleep(3)

base_cpu = samples(10, "app_cpu_usage_percent")
spread = max(base_cpu) - min(base_cpu)
print(f"baseline cpu samples: {[round(v, 1) for v in base_cpu]}  spread={spread:.1f}")
assert spread > 1.0, "baseline is flat; z-score denominator would collapse"

fault(cpu_duty=0.6)
spike_cpu = samples(8, "app_cpu_usage_percent")
print(f"spike cpu samples:    {[round(v, 1) for v in spike_cpu]}")
assert max(spike_cpu) - max(base_cpu) > 15, "cpu fault did not raise cpu"
fault(cpu_duty=0.0)
time.sleep(3)

rss = samples(8, "app_memory_rss_bytes")
fault(leak_mb_per_s=5)
leak_rss = samples(10, "app_memory_rss_bytes")
grew = (leak_rss[-1] - leak_rss[0]) / 1e6
print(f"rss idle MB: {[round(v / 1e6) for v in rss]}")
print(f"rss leak MB: {[round(v / 1e6) for v in leak_rss]}  grew={grew:.0f}MB")
assert grew > 30, "memory leak did not raise rss"
assert all(b >= a - 1e6 for a, b in zip(leak_rss, leak_rss[1:])), "leak not monotonic"
httpx.post(f"{BASE}/fault/clear", timeout=10)
time.sleep(3)

b = scrape()
time.sleep(6)
a = scrape()
flat_lat, flat_cpu = mean_latency(b, a), a["app_cpu_usage_percent"]
fault(latency_ms=300)
time.sleep(3)
b = scrape()
time.sleep(8)
a = scrape()
slow_lat, slow_cpu = mean_latency(b, a), a["app_cpu_usage_percent"]
print(f"latency {flat_lat * 1000:.0f}ms -> {slow_lat * 1000:.0f}ms,  cpu {flat_cpu:.1f} -> {slow_cpu:.1f}")
assert slow_lat > flat_lat + 0.2, "latency fault did not raise latency"
assert slow_cpu < flat_cpu + 15, "latency fault moved cpu; it must stay flat"
fault(latency_ms=0)

b = scrape()
fault(error_rate=0.3)
time.sleep(6)
fault(error_rate=0.0)
a = scrape()
errs = a.get("status:500", 0.0) - b.get("status:500", 0.0)
total = sum(v for k, v in a.items() if k.startswith("status:")) - sum(
    v for k, v in b.items() if k.startswith("status:"))
rate = errs / total
print(f"error rate: {errs:.0f}/{total:.0f} = {rate:.2f}")
assert 0.15 < rate < 0.45, f"error injection off target: {rate}"

_stop.set()
httpx.post(f"{BASE}/fault/clear", timeout=10)
print("ALL CHECKS PASSED")
