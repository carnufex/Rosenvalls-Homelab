# Weft

Team ways of working with coding agents: canvas, shared agent sessions, change-story reviews. Source and docs:
carnufex/weft (`deploy/homelab-app/` is the source of these files; `DEPLOY.md`, `RUNBOOK.md`).

- LAN-only: https://weft.rosenvall.local (internal gateway), sign-in through Authentik (group `Weft Users`, blueprint
  `apps-weft.yaml`), oauth2-proxy sidecar in the pod.
- Namespaces: `weft-system` (the app), `weft-payments` (the example team's agent session pods).
- Secrets: Bitwarden entries `WEFT_*` (homelab project). `WEFT_ANTHROPIC_API_KEY` and `WEFT_GITHUB_TOKEN` are read by
  name and are optional: create them to switch on agents/stories and PR comments.
- Image pin: `kustomization.yaml` (`newTag` + `digest`) and `WEFT_SESSION_IMAGE` in `weft.yaml`; move both with
  `node scripts/bump-pin.mjs kubernetes/applications/weft <tag> <digest>` from the weft repo.

3 am: `kubectl -n weft-system get pods,externalsecret`, `curl -sk https://weft.rosenvall.local/healthz` (version and
revision), alerts `Weft*`.
