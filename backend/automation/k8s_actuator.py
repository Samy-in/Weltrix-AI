"""Kubernetes execution target for the AutoScaler (Phase 3B, Path A).

The scaler is split into seams — decide() wants, shield() permits, execute()
acts — precisely so this module could exist: the "real actuator" the audit
asked for. It speaks the WorkerPool protocol (scale_up(n) / scale_down(n),
delta-based) so the scraper can swap it in via configuration alone, and it
patches a real Deployment's ``spec.replicas`` through the official Python
client.

Path A layout: the compose stack (api, scraper, victim, postgres, redis,
prometheus) keeps running as-is; only the scaling target moves into the kind
cluster. The in-process WorkerPool keeps its load-shedding duties and its
role in pool_status — in k8s mode the scaler's "replicas" are the
Deployment's pods, which is a different population from the scraper's own
workers. That decoupling is deliberate and documented here.

Notes:
- read-then-patch is not atomic; at this scale (2-8 pods, one scraper) the
  race window is irrelevant. HPA ownership of the same field would conflict
  with this actuator — do not enable both on one Deployment.
- The scaler's own bounds (min/max_replicas) already clamp the deltas it
  sends; scale_down() still floors at 1 as a belt-and-braces guard so a
  misconfigured scaler can never park a Deployment at zero.
- ``apps`` is injectable so tests can pass a fake without the kubernetes
  package installed (it is an optional dependency for this module only).
"""
import structlog

log = structlog.get_logger().bind(component="k8s_actuator")


class K8sActuator:
    """Delta-protocol actuator over a Deployment's replica count."""

    def __init__(self, deployment: str, namespace: str = "default",
                 kubeconfig: str = "", apps=None):
        self.deployment = deployment
        self.namespace = namespace
        if apps is None:
            # Lazy import: compose stacks that never set K8S_DEPLOYMENT_NAME
            # must not need the package installed.
            from kubernetes import client, config

            if kubeconfig:
                config.load_kube_config(config_file=kubeconfig)
            else:
                config.load_incluster_config()
            apps = client.AppsV1Api()
        self._apps = apps

    # ── WorkerPool protocol ────────────────────────────────────────────────
    def scale_up(self, n: int) -> None:
        self._patch(self._replicas() + n)

    def scale_down(self, n: int) -> None:
        self._patch(max(1, self._replicas() - n))

    # ── Introspection ──────────────────────────────────────────────────────
    def _replicas(self) -> int:
        dep = self._apps.read_namespaced_deployment(
            self.deployment, self.namespace)
        return dep.spec.replicas

    def get_status(self) -> dict:
        try:
            replicas = self._replicas()
        except Exception:  # API server briefly unreachable — report, don't crash the tick
            log.exception("k8s_status_read_failed", deployment=self.deployment)
            replicas = None
        return {
            "executor": "kubernetes",
            "deployment": self.deployment,
            "namespace": self.namespace,
            "current_replicas": replicas,
        }

    # ── Mutation ───────────────────────────────────────────────────────────
    def _patch(self, target: int) -> None:
        body = {"spec": {"replicas": target}}
        self._apps.patch_namespaced_deployment(
            name=self.deployment, namespace=self.namespace, body=body)
        log.info("k8s_deployment_patched", deployment=self.deployment,
                 namespace=self.namespace, replicas=target)
