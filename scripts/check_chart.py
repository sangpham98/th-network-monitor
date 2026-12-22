"""Validate standard Kubernetes resources and the optional THNM integrations."""

import json
import subprocess
from pathlib import Path

import kubernetes_validate
import yaml


def render(values, invalid=False):
    command = ["helm", "template", "thnm", "deploy/helm", "-n", "staging", "-f", "-"]
    result = subprocess.run(
        command,
        input=json.dumps({"image": "thnm:ci", "sentinel": "127.0.0.1", **values}),
        text=True,
        capture_output=True,
    )
    if invalid:
        assert result.returncode != 0, "Expected Helm to reject invalid configuration"
        return
    assert not result.returncode, result.stderr
    resources = {}
    for obj in yaml.safe_load_all(result.stdout):
        if not obj:
            continue
        if not obj["apiVersion"].startswith("monitoring.coreos.com/"):
            kubernetes_validate.validate(obj, "1.32.0", strict=True)
        resources[obj["kind"], obj["metadata"]["name"]] = obj["spec"]
    return resources


default = render({})
assert default["Deployment", "thnm-web"]["replicas"] == 2
assert default["PodDisruptionBudget", "thnm-web"]["minAvailable"] == 1
assert ("HorizontalPodAutoscaler", "thnm-web") not in default
assert not any(
    kind in {"Probe", "ServiceMonitor", "PrometheusRule", "AlertmanagerConfig"}
    for kind, _ in render({"monitoring": {"enabled": False}})
)
render({"webReplicas": 1}, invalid=True)
render({"autoscaling": {"enabled": True, "maxReplicas": 1}}, invalid=True)
render({"blackbox": {"enabled": True}}, invalid=True)
optional = render(
    {
        "ingress": {"enabled": True, "className": "internal", "host": "test.example", "tlsSecret": "test-tls"},
        "autoscaling": {"enabled": True},
        "networkPolicy": {"enabled": True},
        "blackbox": {"enabled": True, "prober": "blackbox:9115", "targets": ["192.0.2.1"]},
        "alertmanager": {"enabled": True},
    }
)
assert "replicas" not in optional["Deployment", "thnm-web"]
assert optional["Deployment", "thnm-worker"]["replicas"] == 1
assert optional["HorizontalPodAutoscaler", "thnm-web"]["scaleTargetRef"]["name"] == "thnm-web"
assert optional["NetworkPolicy", "thnm-web"]["policyTypes"] == ["Ingress"]
assert "ingress" not in optional["NetworkPolicy", "thnm-worker"]
assert render({"networkPolicy": {"enabled": True, "egress": []}})["NetworkPolicy", "thnm-worker"]["egress"] == []
assert optional["Probe", "thnm-icmp"]["targets"]["staticConfig"]["static"] == ["192.0.2.1"]
assert optional["AlertmanagerConfig", "thnm-alerts"]["route"]["matchers"][0]["value"] == "thnm"
for name, resources in (("default", default), ("optional", optional)):
    Path(f"/tmp/thnm-{name}.yaml").write_text(yaml.safe_dump(resources["PrometheusRule", "thnm"]))

# Parse each dashboard query with the same promtool as the alerting rules.
dashboard = json.loads(Path("deploy/grafana.json").read_text())
queries = [
    {
        "record": f"thnm_test_panel_{panel['id']}",
        "expr": target["expr"].replace("$namespace", "staging").replace("$service", "thnm-web"),
    }
    for panel in dashboard["panels"]
    for target in panel["targets"]
]
assert len(queries) == 10
Path("/tmp/thnm-dashboard.yaml").write_text(yaml.safe_dump({"groups": [{"name": "queries", "rules": queries}]}))

paths = optional["Ingress", "thnm"]["rules"][0]["http"]["paths"]
assert {p["path"] for p in paths if p["pathType"] == "Exact"} == {"/"}
for private in ("/metrics", "/health/ready", "/health/live", "/docs", "/openapi.json"):
    assert not any(private.startswith(p["path"]) for p in paths if p["pathType"] == "Prefix")
assert optional["Deployment", "thnm-web"]["strategy"]["rollingUpdate"]["maxUnavailable"] == 0
assert optional["Pod", "thnm-smoke"]["automountServiceAccountToken"] is False
assert optional["NetworkPolicy", "thnm-web"]["ingress"][0]["from"][0]["podSelector"]["matchLabels"] == {
    "app.kubernetes.io/instance": "thnm",
    "app.kubernetes.io/component": "smoke",
}
ci = render(yaml.safe_load(Path("deploy/ci/values.yaml").read_text()))
assert ci["Ingress", "thnm"]["tls"][0]["hosts"] == ["thnm.test"]
for obj in yaml.safe_load_all(Path("deploy/ci/dependencies.yaml").read_text()):
    kubernetes_validate.validate(obj, "1.32.0", strict=True)
