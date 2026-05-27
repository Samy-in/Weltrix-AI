import time
import threading


class WorkerPool:
    """Simulated worker pool representing application pod capacity.
    
    Models a pool of workers that process incoming requests.
    When load exceeds capacity, load shedding activates (returns 503).
    The scaler can add/remove workers to adjust capacity dynamically.
    """

    def __init__(self, min_workers=2, max_workers=8, requests_per_worker=50):
        self.min_workers = min_workers
        self.max_workers = max_workers
        self.requests_per_worker = requests_per_worker
        self.current_workers = min_workers
        self.queue_depth = 0
        self.total_accepted = 0
        self.total_shed = 0
        self.load_shedding_active = False
        self.shed_threshold = 0.9  # Activate shedding at 90% capacity
        self.recovery_threshold = 0.5  # Deactivate shedding below 50%
        self._lock = threading.Lock()
        self._start_time = time.time()

    @property
    def capacity(self):
        """Total request capacity of the pool."""
        return self.current_workers * self.requests_per_worker

    @property
    def utilization(self):
        """Current utilization as a fraction 0.0 - 1.0."""
        if self.capacity == 0:
            return 1.0
        return min(self.queue_depth / self.capacity, 1.0)

    def scale_up(self, count=1):
        """Add workers to the pool. Returns actual workers added."""
        with self._lock:
            before = self.current_workers
            self.current_workers = min(self.current_workers + count, self.max_workers)
            added = self.current_workers - before
            # Check if we can exit load shedding
            if self.load_shedding_active and self.utilization < self.recovery_threshold:
                self.load_shedding_active = False
            return added

    def scale_down(self, count=1):
        """Remove workers from the pool. Returns actual workers removed."""
        with self._lock:
            before = self.current_workers
            self.current_workers = max(self.current_workers - count, self.min_workers)
            removed = before - self.current_workers
            # Check if we need load shedding after scale down
            if self.utilization >= self.shed_threshold:
                self.load_shedding_active = True
            return removed

    def submit_request(self):
        """Attempt to submit a request to the pool.
        Returns True if accepted, False if shed (rejected).
        """
        with self._lock:
            # Check if load shedding is active
            if self.load_shedding_active:
                self.total_shed += 1
                return False

            # Check if we're at capacity
            if self.queue_depth >= self.capacity * self.shed_threshold:
                self.load_shedding_active = True
                self.total_shed += 1
                return False

            self.queue_depth += 1
            self.total_accepted += 1
            return True

    def tick(self, drain_rate=None):
        """Simulate processing — drain the queue based on worker count.
        Called every scraper cycle to simulate requests being processed.
        """
        with self._lock:
            if drain_rate is None:
                # Each worker processes ~10 requests per tick
                drain_rate = self.current_workers * 10

            self.queue_depth = max(0, self.queue_depth - drain_rate)

            # Auto-recovery: disable shedding when utilization drops
            if self.load_shedding_active and self.utilization < self.recovery_threshold:
                self.load_shedding_active = False

    def add_load(self, count):
        """Simulate incoming request load (used by simulate-load endpoint)."""
        with self._lock:
            self.queue_depth += count
            if self.utilization >= self.shed_threshold:
                self.load_shedding_active = True

    def get_status(self):
        """Return current pool state for API responses."""
        return {
            "current_workers": self.current_workers,
            "min_workers": self.min_workers,
            "max_workers": self.max_workers,
            "capacity": self.capacity,
            "queue_depth": self.queue_depth,
            "utilization_percent": round(self.utilization * 100, 1),
            "load_shedding_active": self.load_shedding_active,
            "total_accepted": self.total_accepted,
            "total_shed": self.total_shed,
            "uptime_seconds": int(time.time() - self._start_time)
        }
