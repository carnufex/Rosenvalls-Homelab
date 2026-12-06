# Runbook: apps, pods and nodes

Alerts from `kubernetes/infrastructure/monitoring/prometheus-stack/homelab-app-alerts.yaml` and `oncall-demo-alerts.yaml`.
Set up access first: `$env:KUBECONFIG = "$PWD\tofu\output\kubeconfig"`. If several apps fail at once, start with the chain in
`AGENTS.md` (Bitwarden token → ExternalSecrets → ArgoCD → routing) before looking at any one app.

## HomelabDeploymentUnavailable

**Means:** a deployment in `hub-central`, `media`, `mypassion` or `blogg` has had unavailable replicas for 10 minutes. The app is
down or degraded.

**Check:**
1. `kubectl -n <ns> get deploy <name>` and `kubectl -n <ns> get pods -l app=<name>`. Look at the pods' state.
2. Crash looping: see [HomelabPodCrashLooping](#homelabpodcrashlooping). Pending: see [HomelabPodStuckPending](#homelabpodstuckpending).
3. `kubectl -n <ns> describe pod <pod>`: events at the bottom (image pull, probe failures, mount errors).
4. A new rollout? `kubectl -n <ns> rollout history deploy/<name>` and `git log -5 -- kubernetes/applications/<app>` here.

**Not this:** the Cloudflare tunnel or the gateway. They give 5xx on every site, not one deployment's replicas.

**Fix:** fix the cause in Git (image tag, config) and let ArgoCD sync. A pod stuck on a dead node: delete the pod.

## HomelabPodCrashLooping

**Means:** a container keeps crashing and Kubernetes backs off restarting it.

**Check:**
1. `kubectl -n <ns> logs <pod> -c <container> --previous`: the last lines before the crash usually say why.
2. `kubectl -n <ns> describe pod <pod>`: `Last State` gives the exit code (137 = killed, usually OOM; 1 = app error).
3. Missing config or secret: `kubectl -n <ns> get externalsecret` (`SecretSynced` must be True).
4. What changed: `git log -5 -- kubernetes/applications/<app>`, and the image tag against the previous ReplicaSet.

**Not this:** node health, unless several namespaces crash at once.

**Fix:** exit 137 → raise the memory limit in Git. Bad release → roll back the image tag in Git. Missing secret → fix the
Bitwarden entry; the ExternalSecret refreshes within its interval.

## HomelabPersistentVolumeClaimPending

**Means:** a `media` PVC has not bound for 10 minutes. The pod using it cannot start.

**Check:**
1. `kubectl -n media describe pvc <name>`: the events name the provisioner's error.
2. NFS-backed claims: the NFS VM must be up and exporting. Run `scripts/verify-media-nfs.ps1`.
3. Longhorn-backed claims: Longhorn must have space. See [storage.md](storage.md#longhornnodestoragelow).

**Not this:** the app itself; it has not started yet.

**Fix:** bring the NFS export back (`docs/storage-and-backups/`), or free Longhorn space.

## HomelabPodStuckPending

**Means:** a pod has not been scheduled or started for 15 minutes.

**Check:**
1. `kubectl -n <ns> describe pod <pod>`: `FailedScheduling` (resources, node selector, taints) or `FailedMount` (volume).
2. Resources: `kubectl describe nodes | Select-String -Pattern "Allocated" -Context 0,6`.
3. Mounts: a Longhorn volume still attached to another node, or an NFS server that does not answer.

**Not this:** the image. A pull error shows as `ImagePullBackOff`, not Pending.

**Fix:** free resources or adjust requests in Git. For a volume stuck attached to a dead node, follow `docs/storage-and-backups/`.

## HomelabNodeMemoryHigh

**Means:** a node has used more than 85 % of its memory for 15 minutes. The kubelet will start evicting pods.

**Check:**
1. Which pods use the most:
   `sum by (pod, namespace) (container_memory_working_set_bytes{node="<node>", container!=""})` in Grafana, top 10.
2. Is one pod growing (a leak) or did many land on the node (scheduling)?

**Not this:** page cache. The alert uses `MemAvailable`, which already counts reclaimable cache.

**Fix:** set or lower the limit on the growing pod in Git. Spread pods if the node is simply full. Restarting a leaking pod is a
stop-gap, not a fix.

## HomelabNodeReadyFlapping

**Means:** a node's Ready condition changed more than once in an hour. Pods on it may be evicted and rescheduled.

**Check:**
1. `kubectl describe node <node>`: Conditions and events (kubelet not posting status, network unavailable, pressure).
2. `talosctl -n <node-ip> dmesg | Select-Object -Last 100` and `talosctl -n <node-ip> services`.
3. The Proxmox host behind it: storage or network trouble on the host takes down all its VMs.

**Not this:** single app restarts on the node. They are a consequence.

**Fix:** a hardware or host problem needs a person on the Proxmox host. Cordon the node meanwhile:
`kubectl cordon <node>` (see `scripts/prepare-node-for-drain.ps1`).

## HomelabPodEvicted

**Means:** the kubelet evicted a pod, usually for memory or disk pressure on the node.

**Check:**
1. `kubectl -n <ns> get pod <pod> -o jsonpath='{.status.message}'`: names the resource.
2. The node's pressure conditions: `kubectl describe node <node>`.

**Not this:** the evicted pod's app. Its replacement usually runs fine elsewhere.

**Fix:** clean up the evicted pods (`kubectl -n <ns> delete pod <pod>`) and fix the node's pressure. See
[HomelabNodeMemoryHigh](#homelabnodememoryhigh), or for disk, `talos-fstrim` and the image cache.

## OncallDemoPodCrashLooping

**Means:** the on-call demo (`oncall-demo/demo-api`) crash loops. This is usually the drill started from Lots
(**Incidents > Sources > Break demo-api**). See `kubernetes/applications/lots/README.md`, "Incidents on the real cluster".

**Check:** Lots' incident for it. The investigation reads the logs and proposes a rollback that waits for approval.

**Not this:** anything outside `oncall-demo`. The demo is isolated on purpose.

**Fix:** approve the proposed rollback in Lots, or roll `demo-api` back to its previous image tag.
