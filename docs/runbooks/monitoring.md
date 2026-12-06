# Runbook: the monitoring stack

Alerts about the monitoring stack itself, from `kubernetes/infrastructure/monitoring/prometheus-stack/prometheus-longterm.yaml`.
`prometheus-longterm` keeps 400 days of a few series (host power and kWh) federated from the main Prometheus, which keeps only days.

## PrometheusLongtermFederationFailing

**Means:** the long-term Prometheus has not scraped `/federate` on the main Prometheus for 15 minutes. The kWh history gets a gap.

**Check:** Status > Targets on prometheus-longterm (`kubectl -n monitoring port-forward svc/prometheus-longterm 9090`), and that
`kube-prometheus-stack-prometheus` is up.

**Not this:** the Proxmox hosts. The main Prometheus still has their data.

**Fix:** follow the target's error. A main Prometheus that is down or restarting comes first.

## PrometheusLongtermNoPowerSeries

**Means:** federation works but carries no `host:rapl_power_watts:rate5m`. The recording rule or the `proxmox-node` scrape is broken
in the main Prometheus.

**Check:** in the main Prometheus, `host:rapl_power_watts:rate5m` and `up{job="proxmox-node"}`.

**Not this:** prometheus-longterm. It is scraping fine.

**Fix:** see [ProxmoxNodeExporterDown](proxmox.md#proxmoxnodeexporterdown) and
[ProxmoxRaplCollectorFailing](proxmox.md#proxmoxraplcollectorfailing).

## PrometheusLongtermDown

**Means:** the long-term Prometheus has not answered for 15 minutes. No energy history is being kept.

**Check:** `kubectl -n monitoring get pod prometheus-prometheus-longterm-0` and its events. Its PVC is single-replica Longhorn
([storage.md](storage.md#longhornvolumedegraded)).

**Not this:** the main Prometheus and its alerts. They are unaffected.

**Fix:** follow the pod's events (PVC attach, OOM). The data survives a pod restart.
