# Runbook: Lots

Alerts from `kubernetes/applications/lots/monitoring.yaml`. Lots' own alerts are not sent to Lots (the Alertmanager route `lots`
excludes `Lots.+`); they reach `#homelab-alerts`. How Lots is set up here: `kubernetes/applications/lots/README.md`. Lots'
operations guide, with a troubleshooting table: [docs/operations.md in carnufex/Lots](https://github.com/carnufex/Lots/blob/main/docs/operations.md).

## LotsDown

**Means:** no Lots shell answers Prometheus' scrape. Lots' web UI, chat and incident investigations are down.

**Check:** `kubectl -n lots get pods`, then `kubectl -n lots logs deploy/lots --previous` if it restarts. A failing config load
names the file and the error at startup.

**Not this:** the model endpoint. Lots starts without it (that is [LotsDependencyDown](#lotsdependencydown)).

**Fix:** fix the config in `kubernetes/applications/lots/gitops/` or roll back the image tag in Git.

## LotsDependencyDown

**Means:** a dependency Lots checks (a model endpoint, an MCP server, the tool pack) is down. Runs that need it fail or wait.

**Check:** the `name` and `kind` labels, then that dependency's pods: `kubectl -n lots get pods` (tool pack), or the model
endpoint's own status.

**Not this:** Lots' shell. It is up and reporting. Nor the dev-box modules (`kind` documents, model, voice on 192.168.1.215):
they are off whenever that machine is, so the rule leaves them out and Lots' own down/back notes cover them.

**Fix:** bring the dependency back. Lots notices by itself.

## LotsDatabaseDown

**Means:** Lots cannot reach its Postgres (`lots-postgresql`). Nothing works.

**Check:** `kubectl -n lots get cluster lots-postgresql` and [database.md](database.md#cnpgclusterdegraded).

**Not this:** the shell's own errors. They follow from the database.

**Fix:** as for the database.

## LotsRunsFailing

**Means:** more than 20 % of Lots runs fail.

**Check:** Lots UI → Runs, filtered to failed: the error of the latest ones. Usually the model (refusing, rate limited) or a tool.

**Not this:** a single user's failing prompts.

**Fix:** follow the error. A model problem: switch the context's model or wait for the provider.

## LotsStuckRuns

**Means:** runs are marked running, but no worker holds their lease.

**Check:** `lots_runs_stuck` in Grafana, and the shell logs.

**Not this:** slow runs. Those still hold a lease.

**Fix:** a replica died mid-run. The lease expires and another replica resumes the run; if not, restart the shell
(`kubectl -n lots rollout restart deploy/lots`).

## LotsModelFailingOver

**Means:** one model keeps failing, so every call waits on it before another model answers. Lots is slow but works.

**Check:** the `model` and `endpoint` labels, and that provider's status.

**Not this:** Lots' own code.

**Fix:** take the model out of the context's list until the provider recovers.

## LotsModelSlow

**Means:** the p95 of model calls is over 30 s. Users wait.

**Check:** which model and endpoint (`histogram_quantile(0.95, sum by (le, model) (rate(lots_model_duration_seconds_bucket[10m])))` in Grafana). A local model (Ollama) may be swapping.

**Not this:** tools. Their time is counted separately.

**Fix:** a faster model in the context, or fix the endpoint.

## LotsSignalsRefused

**Means:** signals to an alert source have been refused or limited for ten minutes: wrong secret, too large, unreadable, or over
`gate.requestsPerMinute`. Alerts are not reaching Lots, or arrive late.

**Check:** the shell log says why, by source: `kubectl -n lots logs deploy/lots | Select-String -Pattern "signal"`.

**Not this:** Alertmanager. Its Slack route still works.

**Fix:** a wrong secret: the source's Bitwarden entry and `alertmanager-lots` must hold the same value. Too many: raise the limit or
fix the sender.

## LotsInvestigationsFailing

**Means:** incident investigations have been failing for 15 minutes. Their runs end as failed, usually because the investigation
context's model is down or refusing.

**Check:** the incident's run in the Lots UI says why.

**Not this:** the alerts themselves. They still reach Slack.

**Fix:** as [LotsRunsFailing](#lotsrunsfailing), for the investigation context.

## LotsIncidentsNotInvestigated

**Means:** ready incidents have waited ten minutes for an investigation run. The investigation worker is stuck or cannot start them.

**Check:** the shell log says why.

**Not this:** the gate. Incidents the gate skipped are listed with their reason and are not "ready".

**Fix:** restart the shell if the worker is stuck.

## LotsDatabaseDumpStale

**Means:** the Lots database has had no successful dump for over 26 hours (`db-dump.yaml` runs nightly at 01:25). There is no fresh
restorable backup.

**Check:** `kubectl -n lots get jobs` and `kubectl -n lots logs job/<lots-db-dump-...>`.

**Not this:** the database itself. It is running.

**Fix:** fix what the job's log names (credentials, target storage), then run it once by hand:
`kubectl -n lots create job --from=cronjob/lots-db-dump lots-db-dump-manual`.

## LotsApprovalBacklog

**Means:** a proposal (e.g. a rollback) has waited for a person's approval longer than expected.

**Check:** Lots UI → Incidents: the proposal and its age.

**Not this:** a fault. Nothing is broken; someone needs to decide.

**Fix:** approve or deny it.
