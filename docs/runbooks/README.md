# Runbooks and the alert contract

Every alert this repo defines (a `PrometheusRule` under `kubernetes/`) follows one contract. Lots Incidents (the AI SRE,
`kubernetes/applications/lots/gitops/incidents-homelab.yaml`) matches alerts to services by their labels and reads the runbook
before it investigates. A person at 3 am needs the same two things.

| Field | Rule |
|---|---|
| `labels.severity` | `info`, `warning` or `critical` |
| `labels.service` | what the alert is about: the app's namespace (`lots`, `media`, `gatebound`), or `platform-<area>` for the platform (`platform-storage`, `platform-ingress`, `platform-nodes`, `platform-hosts`, `platform-monitoring`). An alert that fires per namespace uses `'{{ $labels.namespace }}'`. |
| `annotations.summary` | one line, with the label values that say where |
| `annotations.description` | what it means and the first thing to check (recommended; the check warns) |
| `annotations.runbook_url` | `https://github.com/carnufex/Rosenvalls-Homelab/blob/master/docs/runbooks/<area>.md#<alert-in-lower-case>`, or the app's own runbook (weft keeps its runbook in its repo) |

`python scripts/check-alert-contract.py` checks all of this, including that the runbook file and its heading exist. It runs on every
push and pull request (`.github/workflows/alert-contract.yml`).

## Writing a runbook entry

One heading per alert, named exactly as the alert. Under it:

- **Means**: what is broken, from the user's side.
- **Check**: the commands, in order, that localise it.
- **Not this**: what looks related but is a dead end. The Lots research found these lines cut wasted tool calls the most.
- **Fix**: the safe fix, and what needs a person.

## Runbooks

- [apps.md](apps.md): pods, deployments, PVCs and nodes (`Homelab*`, `OncallDemo*`), and Kingsguard (`Kingsguard*`)
- [storage.md](storage.md): Longhorn (`Longhorn*`)
- [ingress.md](ingress.md): Cilium envoy, the gateways, Cloudflare (`CiliumEnvoy*`, `Gateway*`, `Cloudflare*`)
- [database.md](database.md): CloudNativePG (`CNPG*`)
- [proxmox.md](proxmox.md): the Proxmox hosts and guests (`Proxmox*`)
- [monitoring.md](monitoring.md): the monitoring stack itself (`PrometheusLongterm*`, `Loki*`, `Alloy*`)
- [lots.md](lots.md): Lots itself (`Lots*`)
- weft: [RUNBOOK.md in carnufex/weft](https://weft.rosenvall.se/docs/RUNBOOK.md)
