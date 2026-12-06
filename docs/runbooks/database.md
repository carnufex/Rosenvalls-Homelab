# Runbook: databases (CloudNativePG)

Alerts from `kubernetes/infrastructure/database/cloudnative-pg/rules.yaml`. Postgres clusters run per app (`kubectl get
clusters.postgresql.cnpg.io -A`: authentik, cmdb, lots, ngm). The `cnpg` kubectl plugin helps: `kubectl cnpg status <cluster> -n <ns>`.

## CNPGClusterDegraded

**Means:** a Postgres cluster is not in the healthy phase: failing over, a replica not ready, or the primary down. The app using it
may be down or read-only.

**Check:**
1. `kubectl -n <ns> get cluster <name>` (STATUS) and `kubectl cnpg status <name> -n <ns>`.
2. `kubectl -n <ns> get pods -l cnpg.io/cluster=<name>` and the logs of the pod that is not ready.
3. Its PVC: Longhorn space ([storage.md](storage.md#longhornnodestoragelow)). A full WAL volume stops Postgres.

**Not this:** the app's own errors. They follow from the database.

**Fix:** let the operator fail over by itself. Deleting a primary pod by hand is a person's decision. Restore from backup only per
`docs/storage-and-backups/`.

Note: this alert only works if the CNPG clusters' metrics are scraped. See carnufex/Rosenvalls-Homelab#61.
