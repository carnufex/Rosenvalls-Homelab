# Runbook: Proxmox hosts

Alerts from `kubernetes/infrastructure/monitoring/prometheus-stack/proxmox-telemetry-rules.yaml`. The Proxmox hosts run every
Talos node, the NFS VMs and Home Assistant. Metrics come from two places: `pve-exporter` in the cluster reads the Proxmox VE API
(jobs `proxmox-pve`, `proxmox-pve-node`), and `node_exporter` on each host (job `proxmox-node`, port 9100) gives the host's own
metrics and the RAPL energy readings. Fixing a host needs a person with shell access to it.

## ProxmoxHostDown

**Means:** the Proxmox cluster has seen a host offline for 5 minutes. Every VM on it is down: Talos nodes (expect
`KubeNodeNotReady` and Longhorn alerts as a consequence), and Home Assistant if it was on that host.

**Check:**
1. Is the machine powered and on the network? Ping it, look at it.
2. On another host: `pvecm status` (membership and quorum).

**Not this:** the Kubernetes alerts that follow (nodes not ready, volumes degraded). They clear when the host is back.

**Fix:** a person brings the host back (power, network, hardware). Then check that its VMs started (`qm list`).

## ProxmoxHostMemoryPressure

**Means:** a host stalls on memory (PSI `memory waiting` above 5 % of the time) or has under 3 % `MemAvailable`, for 15 minutes.
Next comes swapping, then the OOM killer, which kills a VM process (a Talos node).

**Check:**
1. Which VMs hold the RAM: `qm list` on the host, or the `pve_memory_usage_bytes` series per guest in Grafana.
2. Is the host swapping: `node_vmstat_pswpout` rate for the host.

**Not this:** 85-90 % used. `desktop` and `eliteDesk2` sit at ~90 % permanently because their VMs are sized to fill them; that
is not pressure.

**Fix:** move or shrink a VM (its size lives in `tofu/terraform.tfvars`, applied with `scripts/tofu.ps1`), or drain a Talos
node on that host first if it has to stop.

## ProxmoxClusterNotQuorate

**Means:** the Proxmox cluster has lost quorum. Running VMs keep running, but no VM can be started, changed or migrated.

**Check:** `pvecm status` on a host that is up: which members are missing.

**Not this:** a single VM's state.

**Fix:** bring the missing hosts back. Lowering expected votes (`pvecm expected 1`) is a person's decision, and only for as long as
the outage lasts.

## ProxmoxGuestDown

**Means:** a VM or container with `onboot=1` has not been running for 10 minutes.

**Check:**
1. Which host it belongs to: `pve_guest_info{id="<id>"}` in Grafana.
2. On that host: `qm status <vmid>` and the task log in the Proxmox UI.

**Not this:** a guest that is stopped on purpose. Set its `onboot` to 0 so the alert stops.

**Fix:** `qm start <vmid>` on its host. If it fails to start, the task log says why (storage, lock).

## ProxmoxNodeExporterDown

**Means:** Prometheus cannot scrape `node_exporter` on a Proxmox host for 10 minutes while the host itself is up. Its host metrics
and energy readings are missing.

**Check:** on the host, `systemctl status prometheus-node-exporter`.

**Not this:** the host. It is up, or `ProxmoxHostDown` would fire instead.

**Fix:** restart the service, or reinstall it with `scripts/install-proxmox-node-exporter.ps1 -Hosts <ip>`.

## ProxmoxPveExporterDown

**Means:** no Proxmox VE API metrics for 10 minutes. `ProxmoxHostDown` and `ProxmoxGuestDown` are blind meanwhile.

**Check:** `kubectl -n monitoring logs deploy/pve-exporter`.

**Not this:** the hosts. They may be fine; only the reading is missing.

**Fix:** a 401 means the API token `root@pam!monitoring` was revoked or changed. Create a new one and put it in the Bitwarden entry
`proxmox-monitoring-token`. The ExternalSecret refreshes it.

## ProxmoxRaplCollectorFailing

**Means:** node_exporter's RAPL collector fails on a host, so its power and kWh panels are empty. Nothing else is affected.

**Check:** on the host, `systemctl cat prometheus-node-exporter` should show the drop-in
`prometheus-node-exporter.service.d/10-homelab-rapl.conf` with `CAP_DAC_READ_SEARCH`.

**Not this:** the host's health.

**Fix:** restore the drop-in (rerun `scripts/install-proxmox-node-exporter.ps1 -Hosts <ip>`), then
`systemctl daemon-reload; systemctl restart prometheus-node-exporter`.
