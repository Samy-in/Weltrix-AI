"""Central configuration. Every tunable lives here, read from the environment once."""
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # ── Storage ────────────────────────────────────────────────────────────
    # SQLite by default so local development needs no services running.
    # Point at Postgres for anything deployed:
    #   postgresql+asyncpg://weltrix:pass@postgres:5432/weltrix
    database_url: str = "sqlite+aiosqlite:///./weltrix.db"
    db_echo: bool = False

    # ── Event bus ──────────────────────────────────────────────────────────
    # Empty => in-process bus (single API replica only).
    # Set redis://redis:6379/0 to fan out across replicas.
    redis_url: str = ""

    # ── Upstream metrics ───────────────────────────────────────────────────
    prometheus_url: str = "http://localhost:9090/api/v1/query"
    api_url: str = "http://localhost:8000"
    simulation_mode: bool = True
    scraper_interval: int = 5

    # ── Detection mode ─────────────────────────────────────────────────────
    # "ensemble" (default) is the 4-model anomaly engine; "static" swaps in a
    # fixed-threshold baseline detector so the two can be measured against
    # each other (baseline comparison runs in harness/).
    detector_mode: Literal["ensemble", "static"] = "ensemble"

    # ── Worker pool ────────────────────────────────────────────────────────
    worker_pool_min: int = 2
    worker_pool_max: int = 8
    requests_per_worker: int = 50
    pool_tick_seconds: float = 2.0

    # ── Kubernetes executor (Phase 3B) ─────────────────────────────────────
    # Empty => the AutoScaler drives the in-process WorkerPool (compose stack).
    # Set k8s_deployment_name and the scaler's execution target becomes a real
    # Deployment, patched through the official Kubernetes client. The in-process
    # pool keeps its load-shedding duties either way.
    k8s_deployment_name: str = ""
    k8s_deployment_namespace: str = "default"
    k8s_kubeconfig: str = ""

    # ── API ────────────────────────────────────────────────────────────────
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]
    # Shared secret the scraper presents on /api/internal/*. Empty disables the
    # check, which is acceptable only when the endpoint is not reachable
    # off-host; set it for anything deployed.
    internal_token: str = ""
    enable_demo_endpoints: bool = True

    # ── Retention ──────────────────────────────────────────────────────────
    metric_retention_rows: int = 5000

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
