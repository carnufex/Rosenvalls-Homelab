# Installs and configures prometheus-node-exporter (Debian package) on every
# Proxmox VE host, so Prometheus can scrape host metrics and CPU energy (RAPL).
# Idempotent: re-run after adding a host or reinstalling one.
#
# Scraped by kubernetes/infrastructure/monitoring/prometheus-stack/proxmox-scrape.yaml
# (job "proxmox-node"). Alert ProxmoxNodeExporterDown fires if a host stops answering.
#
# RAPL: /sys/class/powercap/*/energy_uj is root-only since CVE-2020-8694. The
# exporter runs as user "prometheus"; the systemd drop-in grants that unit (and
# only that unit) CAP_DAC_READ_SEARCH so it can read the counters.
#
# Usage (from the repo root, PowerShell 5.1):
#   .\scripts\install-proxmox-node-exporter.ps1
#   .\scripts\install-proxmox-node-exporter.ps1 -Hosts 192.168.1.121
param(
    [string[]]$Hosts = @(
        "192.168.1.111",  # host1
        "192.168.1.121",  # desktop
        "192.168.1.131",  # clevoP150SM (HP EliteDesk 800 G3 SFF)
        "192.168.1.141",  # htpc
        "192.168.1.151",  # elitedesk1
        "192.168.1.161"   # eliteDesk2
    )
)

$remote = @'
set -eu
export DEBIAN_FRONTEND=noninteractive
if ! dpkg -s prometheus-node-exporter >/dev/null 2>&1; then
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends prometheus-node-exporter
fi

# Proxmox creates tap/fwbr/fwpr/fwln/veth interfaces per guest NIC; drop them
# so series churn does not follow every VM start/stop.
cat > /etc/default/prometheus-node-exporter <<'EOF'
# Managed by Rosenvalls-Homelab scripts/install-proxmox-node-exporter.ps1
ARGS="--collector.rapl --collector.rapl.enable-zone-label --collector.systemd --collector.processes --no-collector.wifi --collector.netdev.device-exclude=^(tap|fwbr|fwpr|fwln|veth|lo).* --collector.filesystem.fs-types-exclude=^(autofs|binfmt_misc|bpf|cgroup2?|configfs|debugfs|devpts|devtmpfs|fusectl|fuse\.lxcfs|hugetlbfs|iso9660|mqueue|nsfs|overlay|proc|procfs|pstore|rpc_pipefs|securityfs|selinuxfs|squashfs|sysfs|tracefs|tmpfs)$"
EOF

mkdir -p /etc/systemd/system/prometheus-node-exporter.service.d
cat > /etc/systemd/system/prometheus-node-exporter.service.d/10-homelab-rapl.conf <<'EOF'
# Managed by Rosenvalls-Homelab scripts/install-proxmox-node-exporter.ps1
# RAPL energy_uj is root-only (CVE-2020-8694); let this unit read it.
[Service]
AmbientCapabilities=CAP_DAC_READ_SEARCH
CapabilityBoundingSet=CAP_DAC_READ_SEARCH
EOF

systemctl daemon-reload
systemctl enable prometheus-node-exporter >/dev/null 2>&1
systemctl restart prometheus-node-exporter
sleep 2
systemctl is-active prometheus-node-exporter
rapl=$(curl -s http://127.0.0.1:9100/metrics | grep -c '^node_rapl_joules_total' || true)
echo "host=$(hostname) rapl_series=$rapl version=$(dpkg-query -W -f='${Version}' prometheus-node-exporter)"
'@

$failed = @()
foreach ($h in $Hosts) {
    Write-Host "== $h"
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"   # PS 5.1 turns native stderr into terminating errors under Stop
    $remote -replace "`r", "" | ssh -o BatchMode=yes -o ConnectTimeout=10 "root@$h" "bash -s"
    $code = $LASTEXITCODE
    $ErrorActionPreference = $prev
    if ($code -ne 0) { $failed += $h; Write-Warning "$h failed (exit $code)" }
}
if ($failed.Count -gt 0) { throw "node-exporter setup failed on: $($failed -join ', ')" }
