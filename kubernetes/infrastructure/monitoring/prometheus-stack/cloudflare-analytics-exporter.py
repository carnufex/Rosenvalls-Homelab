"""Cloudflare zone analytics -> Prometheus (stdlib only).

Every POLL_SECONDS it asks Cloudflare's GraphQL Analytics API about the zone and
serves the result on :9101/metrics. Countries come from httpRequests1hGroups
(free plan), hosts from httpRequestsAdaptiveGroups (sampled; a failure there
does not stop the country metrics).

Metrics are rolling windows, not counters: *_24h is the sum of the last 24
complete hours, *_last_hour the last complete hour.

3 am: cloudflare_exporter_last_success_timestamp_seconds (alert
CloudflareAnalyticsExporterStale) and cloudflare_exporter_query_ok{query}; every
failure is logged as one line "query=<name> error=<message>".
"""

import datetime as dt
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://api.cloudflare.com/client/v4"
TOKEN = os.environ["CF_API_TOKEN"].strip()
ZONE_NAME = os.environ.get("CF_ZONE_NAME", "rosenvall.se")
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "300"))
PORT = int(os.environ.get("PORT", "9101"))

state = {"body": "", "lock": threading.Lock()}
ok = {}
last_success = 0.0
zone_id = None


def log(msg):
    print(f"{dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} zone={ZONE_NAME} {msg}", flush=True)


def call(url, payload=None):
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def gql(query, variables):
    d = call(f"{API}/graphql", {"query": query, "variables": variables})
    if d.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "?") for e in d["errors"]))
    return d["data"]["viewer"]["zones"][0]


Q_HOURLY = """
query($zone: String!, $since: Time!) { viewer { zones(filter: {zoneTag: $zone}) {
  httpRequests1hGroups(limit: 48, filter: {datetime_geq: $since}, orderBy: [datetime_ASC]) {
    dimensions { datetime }
    sum { requests bytes cachedRequests cachedBytes threats pageViews
          countryMap { clientCountryName requests bytes threats }
          responseStatusMap { edgeResponseStatus requests } }
    uniq { uniques }
  } } } }"""

Q_HOSTS = """
query($zone: String!, $since: Time!, $until: Time!) { viewer { zones(filter: {zoneTag: $zone}) {
  httpRequestsAdaptiveGroups(limit: 100, filter: {datetime_geq: $since, datetime_lt: $until},
                             orderBy: [count_DESC]) {
    count dimensions { clientRequestHTTPHost } sum { edgeResponseBytes }
  } } } }"""


def esc(v):
    return str(v).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")


def poll():
    global zone_id, last_success
    lines = []

    def metric(name, help_, typ, samples):
        lines.append(f"# HELP {name} {help_}")
        lines.append(f"# TYPE {name} {typ}")
        for labels, value in samples:
            lbl = ",".join(f'{k}="{esc(v)}"' for k, v in labels.items())
            lines.append(f"{name}{{{lbl}}} {value}" if lbl else f"{name} {value}")

    now = dt.datetime.now(dt.timezone.utc).replace(minute=0, second=0, microsecond=0)
    since = (now - dt.timedelta(hours=24)).strftime("%Y-%m-%dT%H:%M:%SZ")
    until = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    any_ok = False

    try:
        if zone_id is None:
            d = call(f"{API}/zones?name={ZONE_NAME}")
            if not d.get("result"):
                raise RuntimeError(f"zone lookup failed: {d.get('errors')}")
            zone_id = d["result"][0]["id"]
        ok["zone"] = 1
    except Exception as e:  # noqa: BLE001 - one log line per failure is the point
        ok["zone"] = 0
        log(f"query=zone error={e}")

    if zone_id:
        try:
            z = gql(Q_HOURLY, {"zone": zone_id, "since": since})
            hours = [g for g in z["httpRequests1hGroups"] if g["dimensions"]["datetime"] < until]
            tot = {"requests": 0, "bytes": 0, "cachedRequests": 0, "cachedBytes": 0, "threats": 0, "pageViews": 0}
            by_c, bytes_c, thr_c, last_c, status = {}, {}, {}, {}, {}
            for g in hours:
                s = g["sum"]
                for k in tot:
                    tot[k] += s[k]
                for c in s["countryMap"]:
                    n = c["clientCountryName"] or "unknown"
                    by_c[n] = by_c.get(n, 0) + c["requests"]
                    bytes_c[n] = bytes_c.get(n, 0) + c["bytes"]
                    thr_c[n] = thr_c.get(n, 0) + c["threats"]
                for st in s["responseStatusMap"]:
                    status[st["edgeResponseStatus"]] = status.get(st["edgeResponseStatus"], 0) + st["requests"]
            if hours:
                for c in hours[-1]["sum"]["countryMap"]:
                    last_c[c["clientCountryName"] or "unknown"] = c["requests"]
            metric("cloudflare_zone_requests_24h", "Requests at the Cloudflare edge, last 24 complete hours", "gauge",
                   [({}, tot["requests"])])
            metric("cloudflare_zone_cached_requests_24h", "Requests served from Cloudflare cache, last 24h", "gauge",
                   [({}, tot["cachedRequests"])])
            metric("cloudflare_zone_bytes_24h", "Bytes served by the Cloudflare edge, last 24h", "gauge",
                   [({}, tot["bytes"])])
            metric("cloudflare_zone_page_views_24h", "Page views, last 24h", "gauge", [({}, tot["pageViews"])])
            metric("cloudflare_zone_threats_24h", "Requests Cloudflare classed as threats, last 24h", "gauge",
                   [({}, tot["threats"])])
            metric("cloudflare_zone_unique_visitors_last_hour", "Unique visitor IPs, last complete hour", "gauge",
                   [({}, hours[-1]["uniq"]["uniques"] if hours else 0)])
            metric("cloudflare_zone_country_requests_24h", "Requests per client country, last 24h", "gauge",
                   [({"country": k}, v) for k, v in by_c.items()])
            metric("cloudflare_zone_country_bytes_24h", "Bytes per client country, last 24h", "gauge",
                   [({"country": k}, v) for k, v in bytes_c.items()])
            metric("cloudflare_zone_country_threats_24h", "Threat requests per client country, last 24h", "gauge",
                   [({"country": k}, v) for k, v in thr_c.items()])
            metric("cloudflare_zone_country_requests_last_hour", "Requests per client country, last complete hour",
                   "gauge", [({"country": k}, v) for k, v in last_c.items()])
            metric("cloudflare_zone_status_requests_24h", "Requests per edge response status, last 24h", "gauge",
                   [({"status": k}, v) for k, v in status.items()])
            ok["hourly"] = 1
            any_ok = True
        except Exception as e:  # noqa: BLE001
            ok["hourly"] = 0
            log(f"query=hourly error={e}")

        try:
            z = gql(Q_HOSTS, {"zone": zone_id, "since": since, "until": until})
            groups = z["httpRequestsAdaptiveGroups"]
            metric("cloudflare_zone_host_requests_24h", "Requests per host, last 24h (sampled estimate)", "gauge",
                   [({"host": g["dimensions"]["clientRequestHTTPHost"]}, g["count"]) for g in groups])
            metric("cloudflare_zone_host_bytes_24h", "Response bytes per host, last 24h (sampled estimate)", "gauge",
                   [({"host": g["dimensions"]["clientRequestHTTPHost"]}, g["sum"]["edgeResponseBytes"]) for g in groups])
            ok["hosts"] = 1
            any_ok = True
        except Exception as e:  # noqa: BLE001
            ok["hosts"] = 0
            log(f"query=hosts error={e}")

    if any_ok:
        last_success = time.time()
    metric("cloudflare_exporter_query_ok", "1 if the last poll of this query succeeded", "gauge",
           [({"query": k}, v) for k, v in ok.items()])
    metric("cloudflare_exporter_last_success_timestamp_seconds", "Unix time of the last poll with data", "gauge",
           [({}, last_success)])
    with state["lock"]:
        state["body"] = "\n".join(lines) + "\n"


def loop():
    while True:
        try:
            poll()
        except Exception as e:  # noqa: BLE001 - never let the poll thread die
            log(f"query=poll error={e}")
        time.sleep(POLL_SECONDS)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/metrics", "/healthz"):
            self.send_response(404)
            self.end_headers()
            return
        with state["lock"]:
            body = (state["body"] if self.path == "/metrics" else "ok\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    threading.Thread(target=loop, daemon=True).start()
    log(f"listening on :{PORT}, polling every {POLL_SECONDS}s")
    ThreadingHTTPServer(("", PORT), Handler).serve_forever()
    sys.exit(1)
