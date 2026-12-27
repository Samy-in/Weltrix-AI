import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
import time


class AnomalyDetector:
    def __init__(self, rolling_window_size=10, max_history=200, freeze_limit=30):
        self.rolling_window_size = rolling_window_size
        self.max_history = max_history
        self.history = []
        # The z-score reference: recent samples that were NOT anomalous. Keeping
        # it separate from `history` is what stops a sustained fault from
        # raising its own threshold (see _update_baseline).
        self.baseline = []
        # How many consecutive anomalous samples the frozen reference survives
        # before it is thrown away and relearned. ~1.6x the longest incident
        # measured on this stack (19 samples / 93s at a 5s scrape interval).
        self.freeze_limit = freeze_limit
        self._frozen_for = 0
        # Scale inside the pipeline so the same transform is fitted and applied
        # at predict time. Measured no-op for *this* estimator: sklearn's
        # IsolationForest picks a feature uniformly at random and a cut
        # uniformly within that feature's range in the node, so it is exactly
        # invariant to per-feature affine scaling — cpu's 0-100 range does not
        # drown out latency's 0-0.5. The scaler is here so that swapping in any
        # distance- or density-based detector (LOF, OCSVM, kNN) does not
        # silently become range-dominated.
        self.model = make_pipeline(
            StandardScaler(),
            IsolationForest(contamination=0.05, n_estimators=150, random_state=42),
        )
        self.is_trained = False
        # Monotonic count of points ever seen. `len(history)` saturates at
        # max_history, which used to freeze the retrain gate forever.
        self.points_seen = 0
        self.train_count = 0
        self.last_anomaly_time = None
        self.anomaly_count = 0
        self.total_evaluations = 0

    def add_data_point(self, cpu, memory, latency):
        self.history.append({
            "cpu": cpu,
            "memory": memory,
            "latency": latency,
            "timestamp": time.time()
        })
        self.points_seen += 1
        if len(self.history) > self.max_history:
            self.history.pop(0)

    def _update_baseline(self, point):
        """Extend the z-score reference with a sample judged normal.

        Anomalous samples are deliberately excluded. A rolling window that
        includes the fault converges on it: the mean rises to meet the signal,
        the deviation collapses, and the detector loses an incident that is
        still happening.

        shortcut: a fault sustained past `freeze_limit` samples is relearned as
        normal and its incident resolves — the old bug, bounded to ~150s at the
        5s scrape interval instead of ~20s. The cap is what stops a stale
        reference (a noise blip, or a workload whose normal really did shift)
        from holding an incident open indefinitely. Upgrade to a trend- or
        changepoint-based reference when a measured experiment justifies it.
        """
        self.baseline.append(point)
        if len(self.baseline) > self.rolling_window_size:
            self.baseline.pop(0)

    # ─── Model 1: Adaptive Z-Score Detection ───────────────────────────────

    # How far above the reference mean a sample must sit to count as a gross
    # departure: 10x the metric's noise floor, i.e. +5 points cpu or memory,
    # +100ms latency. A 2-sigma excursion is routine on a metric that wanders
    # (cpu swings 10-32 here as load oscillates) and must not freeze anything —
    # that latches ordinary noise into a permanent incident.
    #
    # Deliberately NOT scaled by the window's std: std jumps the moment one
    # fault sample leaks into the reference, so a sigma-based test disarms
    # itself. That feedback loop is what lost the incident in the first place.
    FREEZE_FLOOR_MULTIPLE = 10

    def detect_zscore_anomaly(self):
        """Flag metrics that exceed baseline_mean + 2*std + margin.

        The reference is `self.baseline` (recent *normal* samples) rather than
        the raw rolling window, so a sustained fault cannot raise its own bar.

        Returns (hit, reasons, gross) — `gross` means some metric is far enough
        outside the reference to justify freezing it (see _update_baseline).
        """
        if len(self.baseline) < self.rolling_window_size:
            return False, [], False

        # The window is the frozen/normal reference plus the sample being
        # judged. Including the current sample (as the original rolling window
        # did) damps the threshold on a metric that is merely ramping, which is
        # what keeps the false-positive rate down; the other 10 samples staying
        # normal is what keeps a sustained fault visible.
        window = self.baseline + [self.history[-1]]
        reasons = []
        gross = False

        # Per-metric noise floor: below this the spread is measurement jitter,
        # not signal, so it must not set the scale of the threshold.
        min_std_thresholds = {"cpu": 0.5, "memory": 0.5, "latency": 0.01}

        # Deadband past the sigma threshold, in the metric's own units. A purely
        # relative test disarms itself on a metric that wanders: cpu here swings
        # 10-32 as load oscillates, so the window mean lags the rise and the
        # sample under test clears mean + 2*std by a fraction of a point on
        # ordinary noise. Measured on a 720s null run (no fault injected): four
        # incidents, every one a cpu breach of 0.36-1.12 points. 2.0 points
        # clears the worst observed with headroom and leaves 0 of 142 samples
        # above the anomaly line, while a real cpu fault saturates a core and
        # arrives tens of points high.
        #
        # Latency is deliberately 0. Its fault signature here is a ramp, not a
        # step — Prometheus averages over rate(...[1m]), so a 400ms dependency
        # fault reaches the detector over ~60s in ~30ms increments. A deadband
        # lets the reference absorb each increment, and the fault never breaches
        # at all: measured 18/18 fault samples flagged at margin 0, 0/18 at
        # margin 0.04. The std floor is what suppresses latency jitter.
        breach_margins = {"cpu": 2.0, "memory": 2.0, "latency": 0.0}

        for metric in ["cpu", "memory", "latency"]:
            values = [d[metric] for d in window]
            mean = np.mean(values)
            std = np.std(values)
            current = values[-1]
            floor = min_std_thresholds[metric]

            # Avoid false positives when std is near zero (stable system), and
            # require the breach to clear the sigma threshold by an absolute
            # margin as well (see breach_margins).
            threshold = mean + 2 * max(std, 0.01) + breach_margins[metric]
            # Gross is measured against the reference alone — including the
            # sample under test would let it raise its own bar.
            gross_metric = (current > np.mean(values[:-1])
                            + self.FREEZE_FLOOR_MULTIPLE * floor)

            # The std floor suppresses marginal breaches on a quiet system, but
            # it must not suppress a gross one: a frozen reference is quiet by
            # construction, and the old guard made detection need its own noise.
            if current > threshold and (std > floor or gross_metric):
                reasons.append(f"{metric.upper()} z-score breach ({current:.2f} > {threshold:.2f})")
            if gross_metric:
                gross = True

        return len(reasons) > 0, reasons, gross

    # ─── Model 2: Multi-Feature Isolation Forest ───────────────────────────

    def train_isolation_forest(self):
        if len(self.history) < 20:
            return False

        df = pd.DataFrame(self.history)[["cpu", "memory", "latency"]]
        self.model.fit(df)
        self.is_trained = True
        self.train_count = self.points_seen
        return True

    def detect_isolation_forest_anomaly(self, cpu, memory, latency):
        """Returns (is_anomaly, anomaly_score 0.0-1.0)."""
        if not self.is_trained:
            if not self.train_isolation_forest():
                return False, 0.0

        # Retrain periodically (every 50 new points)
        if self.points_seen - self.train_count >= 50:
            self.train_isolation_forest()

        sample = pd.DataFrame([[cpu, memory, latency]], columns=["cpu", "memory", "latency"])
        prediction = self.model.predict(sample)[0]
        # decision_function: lower = more anomalous, normalize to 0-1
        raw_score = self.model.decision_function(sample)[0]
        # Typical range is roughly -0.5 to 0.5; map to 0-1 (1 = most anomalous)
        anomaly_score = max(0.0, min(1.0, 0.5 - raw_score))

        return prediction == -1, anomaly_score

    # ─── Model 3: Rate-of-Change Spike Detection ──────────────────────────

    def detect_spike(self):
        """Detect sudden jumps by comparing consecutive deltas."""
        if len(self.history) < 3:
            return False, []

        reasons = []
        prev = self.history[-2]
        curr = self.history[-1]

        for metric in ["cpu", "memory", "latency"]:
            delta = abs(curr[metric] - prev[metric])
            # Compute average delta over recent history
            if len(self.history) >= 5:
                deltas = [abs(self.history[i][metric] - self.history[i-1][metric])
                          for i in range(-4, 0)]
                avg_delta = np.mean(deltas) if deltas else 0
            else:
                avg_delta = delta

            # Spike if delta > 3x normal rate AND delta is meaningful
            spike_threshold = max(avg_delta * 3, 5.0 if metric != "latency" else 0.3)
            if delta > spike_threshold:
                reasons.append(f"{metric.upper()} spike detected (Δ{delta:.2f}, normal Δ{avg_delta:.2f})")

        return len(reasons) > 0, reasons

    # ─── Model 4: Slow-Drift Trend Detection (memory) ──────────────────────

    # Measured on this stack (5s scrape, memory as % of the victim's 512MB
    # budget): a 1MB/s leak fault ramps ~+1.0 point/sample near-perfectly
    # linearly, while the null run's warmup (request cache filling) ramps
    # ~+0.3 and flattens. Every sample of the leak sits only ~1 point over
    # the trailing mean — inside the 2-point memory deadband — so the point
    # models above peaked at risk 27.9 and never crossed the 30-point
    # incident line (2026-12-27 null/leak suite). A slope test separates the
    # two by ~2x on both sides.
    TREND_WINDOW = 12       # samples (~60s at the 5s scrape interval)
    TREND_SLOPE_MIN = 0.5   # points/sample (>2.5MB/s against the 512MB budget)
    TREND_R2_MIN = 0.8      # a straight ramp, not noise that happens to trend

    def detect_trend(self):
        """Flag a sustained monotonic memory ramp (slow leak / drift).

        Memory only: cpu and latency faults arrive as steps or fast ramps the
        z-score and spike models already catch (the latency deadband is 0 for
        exactly that reason); trend signals there would only widen the
        false-positive surface.
        """
        if len(self.history) < self.TREND_WINDOW:
            return False, []

        window = self.history[-self.TREND_WINDOW:]
        mem = np.array([d["memory"] for d in window], dtype=float)
        idx = np.arange(len(mem), dtype=float)

        slope = float(np.polyfit(idx, mem, 1)[0])
        # Linearity: a real leak is a straight line; wandering noise that
        # averages out to a slope is not. std==0 makes corrcoef NaN — guard.
        r2 = float(np.corrcoef(idx, mem)[0, 1]) ** 2 if np.std(mem) > 0 else 0.0
        # A ramp rises sample over sample; a step jump (spike model's job)
        # has one big delta and quiet deltas around it.
        positive_deltas = int(np.sum(np.diff(mem) > 0))

        if (slope >= self.TREND_SLOPE_MIN and r2 >= self.TREND_R2_MIN
                and positive_deltas >= self.TREND_WINDOW - 2):
            return True, [
                f"MEMORY trend breach (+{slope:.2f} pts/sample over "
                f"{self.TREND_WINDOW} samples, R²={r2:.2f})"
            ]
        return False, []

    # ─── Composite Risk Scoring ────────────────────────────────────────────

    def compute_risk_score(self, zscore_hit, spike_hit, forest_hit, forest_score,
                           trend_hit=False):
        """Weighted composite score 0-100."""
        score = 0.0

        # Sustained drift contributes 30 points: enough on its own to open a
        # MEDIUM incident for a slow leak no point model can see, without
        # inflating fast-fault scores (which already reach HIGH/CRITICAL).
        if trend_hit:
            score += 30

        # Z-score contributes up to 35 points
        if zscore_hit:
            score += 35

        # Spike detection contributes up to 25 points
        if spike_hit:
            score += 25

        # Isolation Forest contributes up to 40 points (scaled by anomaly_score)
        if forest_hit:
            score += 40 * forest_score
        else:
            score += 10 * forest_score  # Even non-anomaly adds a little if score is high

        return min(100.0, max(0.0, score))

    @staticmethod
    def score_to_level(score):
        if score >= 80:
            return "CRITICAL"
        elif score >= 60:
            return "HIGH"
        elif score >= 30:
            return "MEDIUM"
        return "LOW"

    # ─── Main Evaluation ──────────────────────────────────────────────────

    def evaluate(self, cpu, memory, latency):
        self.add_data_point(cpu, memory, latency)
        self.total_evaluations += 1

        # Run all 4 detection models
        zscore_hit, zscore_reasons, gross_breach = self.detect_zscore_anomaly()
        spike_hit, spike_reasons = self.detect_spike()
        trend_hit, trend_reasons = self.detect_trend()
        forest_hit, forest_score = self.detect_isolation_forest_anomaly(cpu, memory, latency)

        # Composite scoring
        risk_score = self.compute_risk_score(zscore_hit, spike_hit, forest_hit,
                                             forest_score, trend_hit)
        risk_level = self.score_to_level(risk_score)

        reasons = []
        if zscore_reasons:
            reasons.extend(zscore_reasons)
        if spike_reasons:
            reasons.extend(spike_reasons)
        if trend_reasons:
            reasons.extend(trend_reasons)
        if forest_hit:
            reasons.append(f"Isolation Forest anomaly (score: {forest_score:.2f})")

        is_anomaly = risk_score >= 30  # Anything MEDIUM or above

        if is_anomaly:
            self.anomaly_count += 1
            self.last_anomaly_time = time.time()

        if is_anomaly and gross_breach:
            self._frozen_for += 1
            if self._frozen_for > self.freeze_limit:
                # Held the reference too long to still trust it: drop it and
                # relearn from the next rolling_window_size samples.
                self.baseline.clear()
                self._frozen_for = 0
        else:
            # Marginal breaches keep the reference adaptive, as before.
            self._frozen_for = 0
            self._update_baseline(self.history[-1])

        return {
            "anomaly": is_anomaly,
            "risk_level": risk_level,
            "risk_score": round(risk_score, 1),
            "reasons": reasons,
            "forest_score": round(forest_score, 3),
            "models": {
                "zscore": zscore_hit,
                "spike": spike_hit,
                "trend": trend_hit,
                "isolation_forest": forest_hit
            }
        }

    # ─── Model Status Report ──────────────────────────────────────────────

    def get_status(self):
        anomaly_rate = (self.anomaly_count / self.total_evaluations * 100) if self.total_evaluations > 0 else 0
        confidence = "High" if self.train_count >= 100 else "Medium" if self.train_count >= 40 else "Low"

        return {
            "data_points": len(self.history),
            "total_evaluations": self.total_evaluations,
            "is_trained": self.is_trained,
            "train_count": self.train_count,
            "anomaly_count": self.anomaly_count,
            "anomaly_rate_percent": round(anomaly_rate, 1),
            "confidence": confidence,
            "last_anomaly_time": self.last_anomaly_time,
            "models_active": ["Z-Score Adaptive", "Spike Detection", "Trend Detection", "Isolation Forest"] if self.is_trained else ["Z-Score Adaptive", "Spike Detection", "Trend Detection"]
        }
