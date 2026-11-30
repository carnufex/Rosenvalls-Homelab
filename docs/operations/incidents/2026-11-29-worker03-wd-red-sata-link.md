# 2026-11-29 — WD Red SATA link faults on `desktop`: worker-03 Longhorn disk dead, Immich reads failing

**Status (2026-11-30): recovered, watching.** Everything is back up. The owner chose not to touch the
hardware now. If it happens again, follow the runbook under "Decision" and then open `desktop`.
worker-03 runs normally, but Longhorn scheduling on its WD Red disk stays off.

## Update 2026-11-30: stale device-mapper tables, Immich down

**What changed.** At 03:13 UTC the WD Red dropped off the bus after a link reset and came back as a new
device node (`/dev/sdb`, `8:16`). The `WD-red` LVs' device-mapper tables still pointed at the old node
(`8:0`), which no longer exists. From then on **every** read or write to `vm-8004-disk-0` (worker-03
Longhorn) and `vm-8011-disk-0` (Immich on nfs-01) failed at once with EIO. The host logged no new link
errors, because the I/O never reached the disk. At 14:48 UTC nfs-01's ext4 aborted its journal and went
read-only. `immich-server` then crash-looped on its startup write check
(`EROFS ... /data/encoded-video/.immich`), and the OneDrive backup failed with 100 read errors.

How to spot it (on `desktop`):

```
dmsetup table | grep WD--red     # major:minor must match `cat /sys/block/<disk>/dev`
dd if=/dev/WD-red/vm-8011-disk-0 of=/dev/null bs=1M count=64 iflag=direct   # EIO = stale mapping
dd if=/dev/sdb of=/dev/null bs=1M count=64 iflag=direct                     # works = disk is fine
```

Fix: `vgchange --refresh WD-red`. It reloads the tables from LVM metadata and works live; both LVs read
at about 150 MB/s afterwards. The guests' filesystems still have to be repaired: on nfs-01, unmount,
`fsck` and remount; on worker-03, the XFS needs a reboot. **This happens again on every
re-enumeration until the cable or port is fixed.**

**The disk itself looks healthy:** SMART shows `UDMA_CRC_Error_Count` still at 29 (unchanged since
11-29), and 0 reallocated, pending or uncorrectable sectors. Raw reads of `/dev/sdb` are clean.
The faults are link resets (`BadCRC`, `hard resetting link`): 436 since the 11-25 boot, and still
happening (latest 15:50 UTC). That points at the cable or port, so retiring the disk is not needed
on health grounds.

**Data safety.** OneDrive has a complete copy as of 2026-11-28 04:34 UTC (31.2 GiB, 18 726 objects).
A rescue copy of `/srv/nfs/immich` was taken on 2026-11-30 to `host1:/media/lagring/immich-rescue-2026-11-30`.
That is the USB "Expansion HDD", which also holds the Longhorn backups, so it is a rescue copy, not a new
primary. Only 32 GB of the 2 TiB Immich disk is in use.

Done on 2026-11-30 (~15:50–17:00 UTC):

- `vgchange --refresh WD-red` on `desktop`.
- Rescue copy to host1, verified by file list and sizes (18 825 files, 32 GB).
- nfs-01: `nfs-server` stopped, `e2fsck -fy /dev/sdb1` (journal replayed, only the free block and inode
  counts were fixed), remounted rw, `nfs-server` started. `immich-server` restarted and is Ready.
- Manual OneDrive backup job `immich-onedrive-backup-manual-20261130` started. The failed backup and trim
  jobs were deleted.

- ~16:15 UTC: worker-03 rebooted (`talosctl reboot`). XFS replayed its log cleanly, the Longhorn disk is
  `Ready` (100 GiB, 70 GiB free), and `engine-image-ei-2f3240cb` is 9/9. The three sole replicas
  (gatebound-sprites, rosenvall-devops-state, ngm-data) are intact and not marked failed, so no restore
  from backup is needed. worker-03 is uncordoned. Longhorn `allowScheduling=false` stays, so no new
  replicas land on the WD Red.

## Decision (owner, 2026-11-30): no hardware change for now

The owner does not think the cable or port is at fault and will not open `desktop` now. **If this
happens again, the owner opens the machine and checks the WD Red's cable, port and power.** The
"To finish" steps below are kept as the checklist for that.

If it recurs, follow this runbook before touching the hardware:

1. Symptoms: `LonghornDiskNotReady` on worker-03, Immich `EROFS` or crash loop, OneDrive backup I/O errors.
2. On `desktop`: `dmesg -T | grep -E "ata[0-9].*(exception|hard resetting)|Attached SCSI disk"` and
   `dmsetup table | grep WD--red` against `cat /sys/block/sdX/dev`. A mismatch means stale mappings:
   `vgchange --refresh WD-red`.
3. nfs-01 (`ssh debian@192.168.1.231`): `systemctl stop nfs-server; umount /srv/nfs/immich;
   e2fsck -fy /dev/sdb1; mount /srv/nfs/immich; systemctl start nfs-server`, then delete the
   `immich-server` pod.
4. worker-03: `talosctl -n 192.168.1.213 reboot` (XFS log replay).
5. Rerun the OneDrive backup: `kubectl -n immich create job --from=cronjob/immich-onedrive-backup <name>`.
6. Then tell the owner. A second occurrence is the trigger for opening the machine.

Still open:

- The rescue copy `host1:/media/lagring/immich-rescue-2026-11-30` (32 GB) can be deleted once the
  OneDrive backup of 2026-11-30 has finished cleanly.
- Whether worker-03 should keep a Longhorn disk on the WD Red at all. Longhorn replicas on a shared HDD
  are discouraged. worker-01/02/07 have about 155 GiB free between them, which is enough for two
  replicas of everything.

**Impact**

- From 02:08 UTC, worker-03 could not attach Longhorn volumes or run the engine image
  (`engine-image-ei-2f3240cb-*` in `CreateContainerError`, engine image `deploying`, worker-03 `false`).
  Weft's pod landed on worker-03 and its volume would not attach ("data engine image ... is not deployed
  on ... the node"). It worked after it moved to worker-02.
- Seven replicas on worker-03 are lost (see the volume table below). No attached volume was degraded for
  long: Longhorn rebuilt the replicas of cmdb-postgresql-1, cmdb-postgresql-1-wal and oncall-tools-data
  on worker-01/02 by 04:03 UTC.
- Immich: `nfs-01`'s 2 TB data disk (`/srv/nfs/immich`) is on the same WD Red. Since 02:08 UTC reads
  intermittently return `input/output error` (about 700 guest I/O errors an hour). The nightly
  `immich-onedrive-backup` failed (100 read errors on `upload/...` files; rclone correctly refused to
  delete anything off-site). Writes still work.

## Cause

Physical host `desktop` (192.168.1.121), disk `WDC_WD40EFRX-68WT0N0` (`/dev/sdb`, `ata2`, VG `WD-red`):

```
ata2.00: exception Emask 0x10 ... frozen
ata2.00: irq_stat 0x08000000, interface fatal error
ata2: SError: { UnrecovData CommWake 10B8B BadCRC }
ata2.00: failed command: READ FPDMA QUEUED
ata2: hard resetting link
```

557 such exceptions in the host's `dmesg` since boot (2026-11-25), still happening (latest seen
13:36 UTC). The disk re-enumerated at 02:08 UTC (`/dev/disk/by-id/ata-WDC_WD40EFRX...` dated then).
SMART: overall `PASSED`, `Reallocated_Sector_Ct` 0, `Current_Pending_Sector` 0,
`Offline_Uncorrectable` 0, **`UDMA_CRC_Error_Count` 29**, 44 338 power-on hours.

CRC errors with no bad sectors point at the **link (SATA cable, port or power), not the platters**.
It is not a full pool: `WD-red` is at 58% and `local-lvm` at 79%.

The chain on worker-03 (VM 8004; `scsi1` = `WD-red:vm-8004-disk-0`, 100G, `/var/lib/longhorn`):

1. 02:08:12 UTC QEMU passes host EIO to the guest (`Sense Key : Hardware Error`, `critical target error`
   on `sdb`), then `XFS (sdb1): log I/O error -121` → **`Filesystem has been shut down`**.
2. 02:08:24 Longhorn disk `default-disk-081100000000` goes `Ready=False`
   (`open /var/lib/longhorn/longhorn-disk.cfg: input/output error`), so it cannot be scheduled.
3. Every replica on it fails. The engine image binary lives under `/var/lib/longhorn/engine-binaries/`,
   so the engine-image pod cannot start (`stat ... input/output error`).
4. ~03:03 UTC the three volumes attached on worker-03 at that point (iSCSI `sdc`/`sdd`/`sde`) get
   medium errors and their ext4 goes read-only. They have since been attached on other nodes and are
   healthy.

worker-01/02/control-01 are on `local-lvm` (NVMe) on the same host and saw no errors.

## Volumes with a replica on worker-03

| Volume | PVC | State now | Other replicas |
|---|---|---|---|
| pvc-aa4d8319 | cmdb/cmdb-postgresql-1 | attached, healthy | worker-07, worker-02 |
| pvc-afd23e3b | cmdb/cmdb-postgresql-1-wal | attached, healthy | worker-01, -02, -07 |
| pvc-e181e218 | oncall-demo/oncall-tools-data | attached, healthy | worker-02, -07 |
| pvc-69d80e20 | weft-payments/session-619e57e8-work | detached | worker-02 (healthy 2026-11-27) |
| **pvc-0b8a88ba** | gatebound/gatebound-sprites | detached | **none**: backup 2026-11-26 03:18 |
| **pvc-860b91ea** | rosenvall-devops/rosenvall-devops-state | detached | **none**: backup 2026-11-26 03:16 |
| **pvc-eb1cb9a7** | ngm/ngm-data | detached | **none**: backup 2026-11-07 03:03 |

The three bold volumes are detached with `numberOfReplicas: 2` but only one replica, the one on worker-03's
dead filesystem. Detached volumes show robustness `unknown`, so no degraded alert fires for them. Their last
Longhorn backups (on host1 NFS) are from after they were last used, as far as the replica timestamps
show. **Before attaching any of them, restore from that backup** (or bring worker-03's disk back first).
An attach will otherwise fail.

## What was done (2026-11-29 ~14:10 UTC)

- `kubectl cordon worker-03`, plus the annotation `homelab.rosenvall.se/cordon-reason` pointing here.
- `nodes.longhorn.io/worker-03` `spec.allowScheduling=false`, so a remount after a reboot does not put new
  replicas back on the faulty link.
- The stuck `default-daily-backup-29932020` and `weekly-filesystem-trim-29932080` pods on worker-03 were
  deleted; both reran on worker-08/07.
- **Not drained:** nothing running on worker-03 uses a Longhorn volume attached there (argocd controller,
  cloudflared, external-secrets and a few proxies); moving them would only add churn.
- **Not rebooted:** a reboot would replay the XFS log, but on a link that still resets every few
  minutes. Each power action on `desktop` is risky (see the 2026-07-25 and 2026-10-21 incidents).
- New alert `LonghornDiskNotReady` (`longhorn_disk_status{condition="ready"} == 0` for 10m, critical) in
  `prometheus-stack/longhorn-alerts.yaml`. Only indirect alerts fired for this (`KubeDaemonSetRolloutStuck`,
  `KubeContainerWaiting`).

The engine image stays `deploying` (worker-03 false) until the disk is back. That is expected: the
DaemonSet ignores the cordon.

## To finish (needs physical access to `desktop`)

1. Plan a window: `desktop` holds control-01, worker-01/02/03 and nfs-01. Stop Immich first so
   nothing writes to `/srv/nfs/immich`.
2. Shut the host down cleanly and reseat or replace the WD Red's SATA data cable. Move it to another
   motherboard port if possible, and check the power connector.
3. After boot: `dmesg -T | grep -E "ata[0-9].*(exception|BadCRC)"` on `desktop` must stay empty under
   load, and the `UDMA_CRC_Error_Count` raw value must stop growing
   (`smartctl -A /dev/sdb` or Proxmox API `GET /nodes/desktop/disks/smart?disk=/dev/sdb`).
4. On nfs-01: `fsck -n` of the Immich ext4 (offline), then rerun `immich-onedrive-backup` and check
   that it finishes without I/O errors.
5. worker-03: on reboot, Talos remounts `/var/lib/longhorn` and XFS replays its log. Then the Longhorn disk
   must be `Ready`, the engine image `deployed` and `ei-2f3240cb` running on worker-03. Only then:
   `allowScheduling=true` and `kubectl uncordon worker-03`.
6. If the errors persist after the new cable or port, the drive itself is going. Replace it, restore
   the three sole-replica volumes from backup and Immich from OneDrive.

## Lessons

- A host disk-link fault has no in-cluster signal. Prometheus does not scrape Proxmox hosts, and
  `proxmox-storage-alert` only checks pool fill. A host-level check (ATA exceptions or a growing CRC count)
  would have shown this before it took down a filesystem.
- Detached volumes with a single remaining replica are invisible to `LonghornVolumeDegraded`.
