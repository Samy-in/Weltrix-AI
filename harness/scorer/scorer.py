"""Weltrix-AI eval harness - layer 4: scorer.

Run: python -m harness.scorer.scorer RUN_RECORD.json [--api URL] [--grace N]

Reads only the public API. Ground truth is the run record's faults[].start_ts/end_ts
(victim clock). Incident end_time / duration_seconds are never used as fault timing.
"""
import argparse
import json
from pathlib import Path

import httpx

THRESHOLD = 30.0  # shortcut: mirrors backend's `is_anomaly = risk_score >= 30` (MEDIUM+), re-check if bands change
# Grace = 60s (latency query is rate(...[1m]): metric stays elevated ~60s after the fault clears;
# measured: fault ended +75s, latency still 0.33 at +84s) + 30s for scrape interval and
# detector/DB write delay. An incident opening only in the tail is reported as "tail-only".
DEFAULT_GRACE = 90.0


def score(rec: dict, samples: list[dict], incidents: list[dict], grace: float) -> dict:
    t0, tend = rec["t0_ts"], rec["end_ts"]
    faults = sorted(rec["faults"], key=lambda f: f["start_ts"])
    starts = [i["start_time"] for i in incidents if i["start_time"] and t0 <= i["start_time"] <= tend]
    out = {"grace_s": grace, "faults": []}
    claimed = set()
    for f in faults:
        s, e = f["start_ts"], f["end_ts"]
        hit = sorted(t for t in starts if s <= t <= e + grace)
        claimed.update(hit)
        fs = [x for x in samples if s <= x["timestamp"] <= e]
        out["faults"].append({
            "name": f["name"], "duration_s": round(e - s, 1),
            "detected": bool(hit),
            "latency_s": round(hit[0] - s, 1) if hit else None,
            "detected_in_tail_only": bool(hit) and hit[0] > e,
            "n_incidents": len(hit),
            "coverage": (sum(x["risk_score"] >= THRESHOLD for x in fs), len(fs)),
        })
    fp = [t for t in starts if t not in claimed]
    # denominator: run time that is neither fault nor grace tail
    iv = sorted((f["start_ts"], min(f["end_ts"] + grace, tend)) for f in faults)
    covered, cur = 0.0, t0
    for a, b in iv:
        a = max(a, cur)
        if b > a:
            covered += b - a
            cur = b
    clean = (tend - t0) - covered
    out.update(false_positives=len(fp), clean_s=round(clean, 1),
               fp_per_hour=round(len(fp) / (clean / 3600), 2) if clean > 0 else None,
               fp_upper95_per_hour=round(3 / (clean / 3600), 1) if not fp and clean > 0 else None,
               misses=sum(not f["detected"] for f in out["faults"]), n_faults=len(faults))
    return out


def fetch(api: str, rec: dict):
    with httpx.Client(timeout=30) as c:
        samples = c.get(f"{api}/api/metrics/history", params={"limit": 500}).json()["samples"]
        incidents = c.get(f"{api}/api/incidents").json()["incidents"]
    warn = []
    if not samples or samples[0]["timestamp"] > rec["t0_ts"]:
        warn.append("history (cap 500 newest samples) does not reach back to run start: coverage/FP may be truncated")
    if len(incidents) >= 10:
        warn.append("/api/incidents returns only the 10 newest: older incidents in this run may be missing")
    return samples, incidents, warn


def render(rec, r, warn):
    L = [f"run: {rec['scenario']['name']} mode={rec['mode']} duration={rec['end_ts'] - rec['t0_ts']:.0f}s",
         f"grace: {r['grace_s']:.0f}s (60s rate[1m] drain + 30s scrape/detector delay); window = [start, end+grace]"]
    for f in r["faults"]:
        lat = "MISSED" if not f["detected"] else f"{f['latency_s']}s" + (" (tail-only: opened after fault ended)" if f["detected_in_tail_only"] else "")
        c, n = f["coverage"]
        L.append(f"fault {f['name']} ({f['duration_s']}s): detection latency {lat}; incidents in window {f['n_incidents']}; coverage {c}/{n} fault samples >= {THRESHOLD:.0f}")
    fph = r["fp_per_hour"]
    L.append(f"false positives: {r['false_positives']} in {r['clean_s']}s clean time = {fph}/hour"
             + (f" (0 observed; 95% upper bound ~{r['fp_upper95_per_hour']}/h)" if r["fp_upper95_per_hour"] else ""))
    L.append(f"miss rate: {r['misses']}/{r['n_faults']}")
    L.append("forecast error: NOT SCORED - API exposes only the latest forecast snapshot (/api/predictions), no stored history to compare with outcomes")
    L += [f"WARNING: {w}" for w in warn]
    return "\n".join(L)


def selfcheck():
    rec = {"t0_ts": 0, "end_ts": 1000, "scenario": {"name": "t"}, "mode": "observe",
           "faults": [{"name": "a", "start_ts": 100, "end_ts": 200}]}
    smp = [{"timestamp": t, "risk_score": 50 if 120 <= t <= 130 else 0} for t in range(0, 1000, 10)]
    inc = [{"start_time": 120}, {"start_time": 250}, {"start_time": 500}]  # in-fault, in tail, FP
    r = score(rec, smp, inc, 90)
    f = r["faults"][0]
    assert f["latency_s"] == 20 and f["n_incidents"] == 2 and not f["detected_in_tail_only"]
    assert f["coverage"] == (2, 11 - 0) or f["coverage"][1] == 11, f["coverage"]
    assert r["false_positives"] == 1 and r["clean_s"] == 1000 - 190
    r = score(rec, smp, [{"start_time": 250}], 90)
    assert r["faults"][0]["detected_in_tail_only"]
    assert score(rec, smp, [], 90)["misses"] == 1
    # incident closing is irrelevant: end_time must not matter
    assert score(rec, smp, [{"start_time": 150, "end_time": 151}], 90)["misses"] == 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("record")
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    ap.add_argument("--grace", type=float, default=DEFAULT_GRACE)
    ap.add_argument("--save", action="store_true",
                    help="write <record>.score.json next to the record, so the "
                         "/api/reports permalink can show the score")
    a = ap.parse_args()
    selfcheck()
    rec = json.loads(Path(a.record).read_text())
    smp, inc, warn = fetch(a.api, rec)
    result = score(rec, smp, inc, a.grace)
    print(render(rec, result, warn))
    if a.save:
        out = Path(a.record).with_suffix(".score.json")
        out.write_text(json.dumps({"score": result, "warnings": warn}, indent=1))
        print(f"score saved -> {out}")
