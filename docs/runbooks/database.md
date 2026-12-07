# Runbook: databases (CloudNativePG)

Alerts from `kubernetes/infrastructure/database/cloudnative-pg/rules.yaml`. Postgres clusters run per app (`kubectl get
clusters.postgresql.cnpg.io -A`: authentik, cmdb, lots, ngm). The `cnpg` kubectl plugin helps: `kubectl cnpg status <cluster> -n <ns>`.

Metrics come from every instance pod's exporter (port 9187), scraped by the PodMonitor
`cnpg-system/cnpg-instances`. Each series carries `namespace`, `pod` and `cnpg_cluster`. Namespaces with a default-deny
CiliumNetworkPolicy (lots, cmdb) allow 9187 from Prometheus in their `<app>-postgresql` policy; a new app with a database
and a default-deny policy needs the same rule, or its instances show as down.

## CNPGInstanceDown

**Means:** a Postgres instance pod cannot be scraped, or its exporter cannot reach Postgres. With one instance (authentik,
cmdb, lots) the app's database is down.

**Check:**
1. `kubectl -n <ns> get cluster <cnpg_cluster>` (STATUS) and `kubectl cnpg status <cnpg_cluster> -n <ns>`.
2. `kubectl -n <ns> get pods -l cnpg.io/cluster=<cnpg_cluster>` and the logs of the pod that is not ready.
3. Its PVC: Longhorn space ([storage.md](storage.md#longhornnodestoragelow)). A full WAL volume stops Postgres.
4. Only `up == 0` but the cluster is healthy? Then the scrape is blocked: check the namespace's CiliumNetworkPolicy
   allows port 9187 from `monitoring/prometheus` (Hubble: `hubble observe -n <ns> --port 9187 --verdict DROPPED`).

**Not this:** the app's own errors. They follow from the database.

**Fix:** let the operator restart or fail over by itself. Deleting a primary pod by hand is a person's decision. Restore
from backup only per `docs/storage-and-backups/`.

## CNPGClusterNoPrimary

**Means:** every reachable instance of a cluster is in recovery, so nothing accepts writes. A failover is stuck or the
cluster was switched to replica mode.

**Check:**
1. `kubectl cnpg status <cnpg_cluster> -n <ns>`: current primary, target primary, phase.
2. The operator log: `kubectl -n cnpg-system logs deploy/cloudnative-pg --since=30m | grep <cnpg_cluster>`.

**Not this:** [CNPGInstanceDown](#cnpginstancedown) on the only instance. Then there is no series to evaluate and this
alert stays quiet.

**Fix:** if a failover is stuck, `kubectl cnpg promote <cnpg_cluster> <instance> -n <ns>` on the most up-to-date replica.
That is a person's decision: it may lose the lag shown by [CNPGReplicationLagHigh](#cnpgreplicationlaghigh).

## CNPGReplicationLagHigh

**Means:** a replica is more than 5 minutes behind its primary (only ngm runs two instances). A failover now loses that
much data.

**Check:**
1. `kubectl cnpg status <cnpg_cluster> -n <ns>` (replication section).
2. The replica's node: CPU, disk latency (`longhorn_volume_write_latency`), and whether its Longhorn volume is degraded.

**Not this:** a long-running query on the replica (lag then recovers when it ends).

**Fix:** usually the replica's disk or node. If it does not catch up, delete the replica's pod and PVC so the operator
re-clones it (a person's decision; never the primary's).

## CNPGConnectionsNearMax

**Means:** an instance uses more than 80 % of `max_connections`. At 100 % new connections fail and the app errors.

**Check:**
1. Who holds them: `sum by (usename, application_name, state) (cnpg_backends_total{namespace="<ns>"})` in Grafana.
2. Many `idle in transaction`? An app leaks transactions. Many `idle`? A pool is oversized or a deploy doubled the pods.

**Not this:** a database outage. Connections still work.

**Fix:** restart the leaking app, shrink its pool, or raise `max_connections` in the Cluster's `postgresql.parameters`
(a restart of the instance).

## CNPGTransactionIDWraparoundRisk

**Means:** a database's oldest unfrozen transaction is over 1 billion XIDs old. Autovacuum is not keeping up; near
~2.1 billion Postgres refuses writes to protect itself.

**Check:**
1. `kubectl cnpg psql <cnpg_cluster> -n <ns> -- -c "select relname, age(relfrozenxid) from pg_class where relkind='r' order by 2 desc limit 10"`.
2. Long-running or abandoned transactions and replication slots: `pg_stat_activity`, `pg_replication_slots`.

**Not this:** high write volume alone. Age rising steadily with no drop is the sign.

**Fix:** end the blocking transaction or drop the stale slot, then `VACUUM (FREEZE)` the oldest tables.
