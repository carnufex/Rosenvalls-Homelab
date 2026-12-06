# Runbook: ingress (Cloudflare tunnel, Cilium gateways, envoy)

Alerts from `kubernetes/infrastructure/monitoring/prometheus-stack/cilium-envoy-alerts.yaml` and `gateway-traffic.yaml`. The public
path is Cloudflare → `cloudflared` (namespace `cloudflare`) → `gateway/external` (Cilium envoy) → HTTPRoute → Service. The
`cloudflare-gateway-routing` skill (`.claude/skills/`) walks the whole chain. Grafana dashboard: "Gateway traffic".

## CiliumEnvoyNoListeners

**Means:** cilium-envoy on a node has no listeners: it lost its xDS stream from cilium-agent. If that node announces a gateway
LoadBalancer IP (192.168.1.220 internal, .222 external), all LAN traffic to it is dropped, although in-cluster probes succeed.

**Check:** `kubectl -n kube-system get pods -l k8s-app=cilium-envoy -o wide`, and find the pod on the alert's node.

**Not this:** restarting cilium-agent. That is NOT enough: cilium-envoy is a separate DaemonSet.

**Fix:** `kubectl -n kube-system delete pod <cilium-envoy pod on that node>`. It comes back with its listeners.

## CiliumEnvoyLdsUpdateFailing

**Means:** cilium-envoy on a node fails or rejects listener updates. Routes changed since then do not take effect on that node.

**Check:**
1. `kubectl -n kube-system logs <cilium-envoy pod> | Select-String -Pattern "rejected|error"`.
2. The most recent HTTPRoute or Gateway change in Git: an invalid route can be rejected.

**Not this:** the backends. Old routes still work.

**Fix:** fix or revert the offending route in Git. If nothing changed, restart the envoy pod on that node.

## CiliumEnvoyNotLive

**Means:** cilium-envoy on a node is not in the LIVE state. Gateway traffic handled by that node may fail.

**Check:** the pod's logs and restarts on that node, and `kubectl -n kube-system get pods -l k8s-app=cilium -o wide` for its agent.

**Not this:** apps on other nodes.

**Fix:** delete the cilium-envoy pod on that node. If it does not recover, check the node ([apps.md](apps.md#homelabnodereadyflapping)).

## GatewayBackend5xxHigh

**Means:** more than 10 % of requests through a gateway to one app's backend (`backend` label: the Kubernetes Service) got a 5xx
for 15 minutes. Users of that app see errors.

**Check:**
1. A 503 with no pod restarts usually means no ready endpoints:
   `kubectl -n <ns> get endpointslices -l kubernetes.io/service-name=<backend>`.
2. Otherwise read the app's logs: `kubectl -n <ns> logs deploy/<app> --since=30m`, or Loki `{namespace="<ns>"} |= "error"`.
3. What changed: the app's last image bump in Git.

**Not this:** the tunnel or envoy. Those fail every app, not one, and have their own alerts.

**Fix:** fix or roll back the app in Git.

## CloudflaredTunnelDown

**Means:** no cloudflared pod has a connection to the Cloudflare edge. Every `*.rosenvall.se` site returns Cloudflare 530/1033.

**Check:**
1. `kubectl -n cloudflare get pods` and `kubectl -n cloudflare logs deploy/cloudflared --since=15m`.
2. `kubectl -n cloudflare get externalsecret`: the tunnel token comes from Bitwarden. If it fails, check the bootstrap secret
   `bitwarden-access-token` (`AGENTS.md`, "Critical Bootstrap Secret").
3. The internet connection itself.

**Not this:** the gateway or the apps. Internal `*.rosenvall.local` sites still work when only the tunnel is down.

**Fix:** restore the secret chain, then `kubectl -n cloudflare rollout restart deploy/cloudflared`. Follow the
`cloudflare-gateway-routing` skill.

## CloudflareAnalyticsExporterStale

**Means:** `cloudflare-analytics-exporter` has not fetched Cloudflare analytics for over an hour. Only the countries and hosts
panels go stale; no traffic is affected.

**Check:** `kubectl -n monitoring logs deploy/cloudflare-analytics-exporter`. It names the failing query and Cloudflare's error.

**Not this:** the tunnel. Traffic is fine.

**Fix:** a permission error means the Bitwarden "Cloudflare" token lacks Zone > Analytics > Read. Fix the token, then restart the
exporter.
