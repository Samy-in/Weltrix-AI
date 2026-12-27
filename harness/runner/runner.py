"""Weltrix-AI eval harness - layers 2+3: load generator and fault injector on one clock.

Run: python -m harness.runner.runner harness/scenarios/null.json [--victim URL] [--mode observe|enforce] [--out DIR]

Scenario JSON: name, duration_s, base_rps, period_s, amp, jitter, seed, faults[].
Fault: {name, start, end, victim?: {fault keys}, rps?: level during interval}.
Times are seconds from scenario t0. The run record labels faults with the VICTIM's
ts (returned on every control response), never the runner's clock.
"""
import argparse
import asyncio
import json
import math
import random
import time
from pathlib import Path

import httpx

MAX_INFLIGHT = 200


def validate(sc: dict) -> None:
    for k in ("name", "duration_s", "base_rps", "period_s", "amp", "jitter", "faults"):
        if k not in sc:
            raise ValueError(f"missing key {k}")
    rps = {float(sc["base_rps"])}
    duty = {0.0}
    last_end = 0
    for f in sorted(sc["faults"], key=lambda f: f["start"]):
        if not 0 <= f["start"] < f["end"] <= sc["duration_s"]:
            raise ValueError(f"fault {f.get('name')}: bad interval")
        if f["start"] < last_end:
            raise ValueError("overlapping faults not supported")  # clear would end both
        last_end = f["end"]
        if "rps" in f:
            rps.add(float(f["rps"]))
        duty.add(float(f.get("victim", {}).get("cpu_duty", 0.0)))
        if not f.get("rps") and not f.get("victim"):
            raise ValueError(f"fault {f.get('name')}: does nothing")
    if len(rps) > 1 and len(duty) > 1:
        raise ValueError("scenario varies both rps and cpu_duty: they contend for one GIL-bound core")


def build_events(sc: dict) -> list[dict]:
    ev = []
    for f in sc["faults"]:
        ev.append({"at": f["start"], "fault": f["name"], "edge": "start",
                   "victim": f.get("victim", {}), "rps": f.get("rps")})
        ev.append({"at": f["end"], "fault": f["name"], "edge": "end", "victim": f.get("victim", {}),
                   "rps": sc["base_rps"] if "rps" in f else None})
    return sorted(ev, key=lambda e: e["at"])


def route(e: dict) -> tuple[str, dict]:
    """Which victim call an event makes. Pure on purpose: this is the path that
    actually applies faults, so selfcheck can cover it without a live victim."""
    if e["edge"] == "start":
        return "/fault", e["victim"]       # {} for a load-only fault; still returns a ts
    if e["victim"]:
        return "/fault/clear", {}          # end of a victim fault: drop held memory too
    return "/fault", {}                    # end of a load-only fault: ts only


class Run:
    def __init__(self, sc, victim, client):
        self.sc, self.v, self.c = sc, victim, client
        self.level = float(sc["base_rps"])
        self.rng = random.Random(sc.get("seed"))
        self.sec = {}  # second -> [target_sum, target_n, sent, ok, err, lat_sum]
        self.events = []

    def rate(self, t):
        s = self.sc
        r = self.level * (1 + s["amp"] * math.sin(2 * math.pi * t / s["period_s"])
                          + self.rng.gauss(0, s["jitter"]))
        return max(0.1 * self.level, r)

    async def control(self, path, body):
        w0 = time.time()
        r = await self.c.post(self.v + path, json=body)
        w1 = time.time()
        r.raise_for_status()
        return r.json()["ts"], w0, w1

    async def one(self, b):
        t0 = time.perf_counter()
        try:
            r = (await self.c.get(self.v + "/work")).status_code
        except httpx.HTTPError:
            r = 0
        b[4 if r != 200 else 3] += 1
        b[5] += time.perf_counter() - t0

    async def load(self, t0, stop):
        sem = asyncio.Semaphore(MAX_INFLIGHT)
        tasks, nxt = set(), 0.0
        while (t := time.perf_counter() - t0) < stop:
            r = self.rate(t)
            b = self.sec.setdefault(int(t), [0, 0, 0, 0, 0, 0.0])
            b[0] += r
            b[1] += 1
            b[2] += 1
            # pace on schedule (nxt), not "sleep 1/r after finishing", so slow responses don't lower offered load
            nxt += 1 / r
            if sem.locked():
                b[4] += 1  # shed: victim saturated; counted as error, not hidden
            else:
                await sem.acquire()
                task = asyncio.create_task(self.one(b))
                task.add_done_callback(lambda _t: sem.release())
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            await asyncio.sleep(max(0, nxt - (time.perf_counter() - t0)))
        await asyncio.gather(*tasks)

    async def control_loop(self, t0, v0):
        for e in build_events(self.sc):
            await asyncio.sleep(max(0, e["at"] - (time.perf_counter() - t0)))
            if e["rps"] is not None:
                self.level = float(e["rps"])
            path, body = route(e)
            ts, w0, w1 = await self.control(path, body)
            self.events.append({**{k: e[k] for k in ("fault", "edge", "victim")},
                                "rps_level": e["rps"], "intended_at_s": e["at"],
                                "intended_ts": v0 + e["at"], "victim_ts": ts,
                                "drift_s": ts - (v0 + e["at"]), "runner_sent_ts": w0, "runner_recv_ts": w1})


async def main_async(sc, victim, mode, outdir):
    validate(sc)
    async with httpx.AsyncClient(timeout=30, limits=httpx.Limits(max_connections=MAX_INFLIGHT)) as c:
        run = Run(sc, victim, c)
        v0, w0, w1 = await run.control("/fault/clear", {})  # clean slate; its ts is t0 on the victim clock
        t0 = time.perf_counter()
        try:
            await asyncio.gather(run.load(t0, sc["duration_s"]), run.control_loop(t0, v0))
        finally:
            vend, _, _ = await run.control("/fault/clear", {})
    ev = run.events
    series = [{"t": s, "target_rps": b[0] / b[1], "sent": b[2], "ok": b[3], "err": b[4],
               "mean_latency_ms": 1000 * b[5] / max(1, b[3] + b[4])} for s, b in sorted(run.sec.items())]
    faults = []
    for f in sc["faults"]:
        st = next(e for e in ev if e["fault"] == f["name"] and e["edge"] == "start")
        en = next(e for e in ev if e["fault"] == f["name"] and e["edge"] == "end")
        faults.append({"name": f["name"], "spec": {k: f[k] for k in ("victim", "rps") if k in f},
                       "start_ts": st["victim_ts"], "end_ts": en["victim_ts"]})
    tot = sum(x["sent"] for x in series)
    rec = {"schema": 1, "scenario": sc, "mode": mode, "victim_url": victim,
           "clock": "victim_ts (epoch seconds, victim clock); all *_ts fields use it unless prefixed runner_",
           "t0_ts": v0, "t0_runner_ts": w1, "end_ts": vend, "faults": faults, "events": ev,
           "load": series,
           "summary": {"requested_mean_rps": sum(x["target_rps"] for x in series) / len(series),
                       "achieved_mean_rps": tot / sc["duration_s"],
                       "ok": sum(x["ok"] for x in series), "err": sum(x["err"] for x in series),
                       "max_abs_drift_s": max((abs(e["drift_s"]) for e in ev), default=0.0)}}
    outdir.mkdir(parents=True, exist_ok=True)
    p = outdir / f"{sc['name']}_{mode}_{int(v0)}.json"
    p.write_text(json.dumps(rec, indent=1))
    print(p)
    print(json.dumps(rec["summary"]))


def selfcheck():
    base = {"name": "x", "duration_s": 100, "base_rps": 5, "period_s": 10, "amp": .1, "jitter": .1,
            "faults": [{"name": "a", "start": 10, "end": 20, "rps": 20}]}
    validate(base)
    bad = {**base, "faults": [{"name": "a", "start": 10, "end": 20, "rps": 20, "victim": {"cpu_duty": .5}}]}
    try:
        validate(bad)
        raise SystemExit("should reject rps+cpu_duty")
    except ValueError:
        pass
    assert [e["rps"] for e in build_events(base)] == [20, 5]

    # Fault application. A leak that silently never fires still produces a clean
    # run record, so the scorer would read a labelled interval with no signal in
    # it and blame the detector. Cover the routing, not just the scheduling.
    leak = {**base, "faults": [{"name": "a", "start": 10, "end": 20,
                                "victim": {"leak_mb_per_s": 5}}]}
    start, end = build_events(leak)
    assert route(start) == ("/fault", {"leak_mb_per_s": 5}), "start must apply the fault"
    assert route(end) == ("/fault/clear", {}), "end must clear it"
    lo_start, lo_end = build_events(base)
    assert route(lo_start) == ("/fault", {}), "load-only start: ts only, no victim fault"
    assert route(lo_end) == ("/fault", {}), "load-only end: ts only, nothing to clear"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario")
    ap.add_argument("--victim", default="http://127.0.0.1:8100")
    ap.add_argument("--mode", default="observe", choices=["observe", "enforce"],
                    help="label only: records which Weltrix mode the operator set; runner does not set it")
    ap.add_argument("--out", default=str(Path(__file__).parent.parent / "runs"))
    a = ap.parse_args()
    selfcheck()
    asyncio.run(main_async(json.loads(Path(a.scenario).read_text()), a.victim, a.mode, Path(a.out)))
