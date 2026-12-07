# Runbook: Longhorn storage

Alerts from `kubernetes/infrastructure/monitoring/prometheus-stack/longhorn-alerts.yaml`. Longhorn runs only on the disk nodes and
capacity is tight by design: bulk data lives on NFS (`docs/storage-and-backups/`). The Longhorn UI is on the internal gateway.

## LonghornVolumeDegraded

**Means:** a volume has fewer healthy replicas than it should. It still works, but one more failure loses data.

**Check:**
1. Longhorn UI → Volume → replicas, or `kubectl -n longhorn-system get replicas.longhorn.io -l longhornvolume=<volume>`.
2. `ReplicaSchedulingFailure` in the volume's events means no node has space. Go to
   [LonghornNodeStorageLow](#longhornnodestoragelow).
3. Is a disk node down? `kubectl get nodes`.

**Not this:** the app using the volume. It keeps running on the remaining replica.

**Fix:** free space or bring the node back; Longhorn rebuilds the replica by itself. Do not delete replicas by hand.

## LonghornVolumeFaulted

**Means:** a volume has no usable replica. The app using it is down and data may be lost.

**Check:**
1. Longhorn UI → Volume → replicas and their last-healthy times.
2. `LonghornDiskNotReady` on the nodes that held the replicas.

**Not this:** restarting the app. It cannot attach the volume.

**Fix:** this needs a person. Salvage the most recent replica in the Longhorn UI, or restore from backup
(`docs/storage-and-backups/`, `docs/disaster-recovery/`).

## LonghornDiskNotReady

**Means:** Longhorn cannot use a disk on a node. Volumes cannot attach there, and its replicas are gone.

**Check:**
1. `kubectl -n longhorn-system get nodes.longhorn.io <node> -o yaml`: the disk's conditions and reason.
2. `talosctl -n <node-ip> dmesg`: I/O errors.
3. The Proxmox host's `dmesg`: SATA link resets or a failing disk.

**Not this:** Longhorn's own pods, if they are Running.

**Fix:** a failing disk needs a person on the Proxmox host. A filesystem that is full or read-only after an I/O error usually needs
the node rebooted.

## LonghornNodeStorageLow

**Means:** a Longhorn node is more than 85 % full. New replicas will not schedule there, and degraded volumes will not heal.

**Check:**
1. Longhorn UI → Node → the largest volumes, or
   `topk(10, longhorn_volume_actual_size_bytes)` in Grafana.
2. Snapshots: `kubectl -n longhorn-system get snapshots.longhorn.io` (count per volume).
3. Has `talos-fstrim` run this week? (`kubectl -n monitoring get pods -l app.kubernetes.io/name=talos-fstrim`)

**Not this:** NFS. Media and photos are on NFS and do not count here.

**Fix:** delete old snapshots, move bulk data to NFS, shrink retention (Prometheus and Loki volumes are the big ones), or add disk.

## LonghornNodeStorageCritical

**Means:** a Longhorn node is more than 95 % full. Writes to volumes there may fail.

**Check:** as [LonghornNodeStorageLow](#longhornnodestoragelow), now urgent.

**Not this:** the apps reporting write errors. They are a consequence.

**Fix:** free space now (snapshots first). A person decides what data to move or delete.

## LonghornVolumeBackupStale

**Means:** an attached Longhorn volume has not had a successful backup in 36 hours. The `default-daily-backup` recurring job (03:00, group `default`) skipped or failed it, so a restore would lose more than a day.

**Check:**
1. Which volumes: `(time() - longhorn_volume_last_backup_at) / 3600` in Grafana, or
   `kubectl -n longhorn-system get volumes.longhorn.io -o custom-columns=NAME:.metadata.name,NS:.status.kubernetesStatus.namespace,LAST:.status.lastBackupAt`.
2. Failed backups: `kubectl -n longhorn-system get backups.longhorn.io --sort-by=.metadata.creationTimestamp | tail` (state `Error` and its message).
3. The job pods: `kubectl -n longhorn-system get pods -l recurring-job.longhorn.io=default-daily-backup` and their logs.
4. Is the volume in the `default` recurring-job group? (`kubectl -n longhorn-system get volume <vol> --show-labels`)

**Not this:** paused apps (detached volumes in the `cold` group), Prometheus (`disposable`) and CNPG volumes (`cnpg`, protected by dumps). The alert excludes them.

**Fix:** if the backup target is down, see [LonghornBackupTargetUnavailable](#longhornbackuptargetunavailable). Otherwise take a manual backup from the Longhorn UI (Volume → Create Backup) and fix the cause in the job log (usually a degraded volume or a full NFS export). If a new volume should be backed up, label it into the `default` group.

## LonghornBackupTargetUnavailable

**Means:** Longhorn cannot reach its backup target (`nfs://192.168.1.230:/srv/nfs/backup/longhorn`). Every backup fails until it is back.

**Check:**
1. `kubectl -n longhorn-system get backuptargets.longhorn.io` (AVAILABLE, and the condition message with `-o yaml`).
2. The NFS VM at 192.168.1.230: is it up, is the export there, is the disk full?
3. Was a node added or replaced? Its IP must be in the NFS export allowlist.

**Not this:** a single failed backup. That is [LonghornVolumeBackupStale](#longhornvolumebackupstale).

**Fix:** bring the NFS export back (start the VM, free space, add the node IP to the allowlist). Longhorn retries on its own; the next 03:00 run catches up, or take manual backups of the critical volumes.
