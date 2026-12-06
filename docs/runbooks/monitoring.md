# Runbook: the monitoring stack

Alerts about the monitoring stack itself, from `kubernetes/infrastructure/monitoring/prometheus-stack/prometheus-longterm.yaml` and
`kubernetes/infrastructure/monitoring/loki/alerts.yaml` (Loki and Alloy).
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

## LokiDown

**Means:** Loki (`loki-0`, `kubernetes/infrastructure/monitoring/loki`) has not answered for 10 minutes. No logs are stored or
searchable: Grafana's log panels and the Lots investigations that read logs are blind. Alloy retries, then drops lines.

**Check:** `kubectl -n monitoring get pod loki-0`, its events, and `kubectl -n monitoring logs loki-0 --previous`. A full volume:
[LokiStorageFilling](#lokistoragefilling). An OOM kill: the limit in `loki/values.yaml`.

**Not this:** Alloy. It is the client and recovers by itself when Loki is back.

**Fix:** follow the pod's error. The data is on its PVC (single-replica Longhorn) and survives a restart.

## LokiIngestionStopped

**Means:** Loki is up but no log lines have arrived for 15 minutes.

**Check:** `kubectl -n monitoring get pods -l app.kubernetes.io/instance=alloy -o wide` and
`kubectl -n monitoring logs ds/alloy -c alloy --tail=50` (errors from `loki.write`).

**Not this:** the apps. They still log to stdout; only shipping has stopped.

**Fix:** a broken Alloy config shows in its log and in Alloy's UI (port 12345). Revert the change to `alloy/values.yaml`.

## LokiRequestErrors

**Means:** more than 10 % of one Loki route's requests return 5xx. On the push route logs are lost; on the query routes Grafana and
Lots cannot read logs.

**Check:** `kubectl -n monitoring logs loki-0 --since=30m | Select-String "level=error"`. The `route` label says which path.

**Not this:** a single slow query in Grafana; that is a timeout, not a 5xx.

**Fix:** follow the error: a full disk ([LokiStorageFilling](#lokistoragefilling)), memory, or a corrupt WAL after a crash (restart
the pod).

## LokiStorageFilling

**Means:** Loki's 10Gi volume is over 85 % full. When it fills, Loki stops accepting logs.

**Check:** which app logs the most: `topk(10, sum by (namespace) (bytes_rate({namespace=~".+"}[1h])))` in Grafana Explore, or
Logs Drilldown.

**Not this:** retention. The compactor deletes chunks older than 7 days every 10 minutes.

**Fix:** quiet the noisy app (its log level), lower `retention_period` in `loki/values.yaml`, or grow the PVC. Longhorn is tight:
check [LonghornNodeStorageLow](storage.md#longhornnodestoragelow) first.

## AlloyNotRunningOnNode

**Means:** the `alloy` DaemonSet has unavailable pods. Logs of the pods on those nodes are not collected; they are still on the node
and are read when Alloy comes back, as long as the kubelet has not rotated them away.

**Check:** `kubectl -n monitoring get pods -l app.kubernetes.io/instance=alloy -o wide` and the failing pod's events.

**Not this:** the node's apps.

**Fix:** follow the pod's events (a node that is down, image pull, the hostPath `/var/lib/alloy`).

## AlloyEventsDown

**Means:** `alloy-events` is not running, so Kubernetes events (`{job="integrations/kubernetes/eventhandler"}`) are missing from Loki.
Events still exist in the API for about an hour.

**Check:** `kubectl -n monitoring get deploy alloy-events` and `kubectl -n monitoring logs deploy/alloy-events --tail=50`.

**Not this:** the pod logs; the DaemonSet ships those.

**Fix:** follow the log. A permission error means its ClusterRole lost `events` (chart values).

## AlloyLogsDropped

**Means:** Alloy gave up delivering log lines to Loki. Those lines are lost.

**Check:** the Alloy pod's log, `loki.write` errors: connection refused (Loki down), 429 (over `ingestion_rate_mb`), or "entry too
far behind" (old lines replayed after a long outage).

**Not this:** Alloy reading files; reading works, sending does not.

**Fix:** Loki down: [LokiDown](#lokidown). 429: raise `ingestion_rate_mb` in `loki/values.yaml` or quiet the noisy app. Old lines
after an outage stop by themselves.
