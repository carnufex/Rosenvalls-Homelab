#!/usr/bin/env python3
"""Check that every alert rule in this repo meets the alert contract (docs/runbooks/README.md).

Every `alert:` in a PrometheusRule under kubernetes/ must have:
  labels.severity       info | warning | critical
  labels.service        the service the alert is about: an app's namespace, or platform-<area>; may be a template
  annotations.summary
  annotations.runbook_url
                        https://. A link into this repo
                        (https://github.com/carnufex/Rosenvalls-Homelab/blob/master/<path>#<anchor>) must name a file that
                        exists and a heading that gives that anchor.
A missing annotations.description is reported as a warning only.

Usage: python scripts/check-alert-contract.py [repo root]   (exit 1 on any violation)
Rules that come from Helm charts (kube-prometheus-stack, the Authentik chart) are not in Git and are not checked.
"""
import os
import re
import sys

import yaml

REPO_URL = "https://github.com/carnufex/Rosenvalls-Homelab/blob/master/"
SEVERITIES = {"info", "warning", "critical"}
SERVICE = re.compile(r"^([a-z0-9][a-z0-9-]*|\{\{ *\$labels\.[a-z_]+ *\}\})$")


def anchors(path):
    """GitHub's heading anchors in a Markdown file: lower case, punctuation dropped, spaces to dashes."""
    out = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = re.match(r"^#{1,6}\s+(.*?)\s*#*\s*$", line)
            if m:
                text = re.sub(r"[`*_]", "", m.group(1)).strip().lower()
                out.add(re.sub(r"[^\w\- ]", "", text).replace(" ", "-"))
    return out


def rule_files(root):
    for base, dirs, files in os.walk(os.path.join(root, "kubernetes")):
        dirs[:] = [d for d in dirs if d != "charts"]  # vendored Helm charts
        for name in files:
            if name.endswith((".yaml", ".yml")):
                path = os.path.join(base, name)
                with open(path, encoding="utf-8") as f:
                    if "kind: PrometheusRule" in f.read():
                        yield path


def check(root):
    errors, warnings, count = [], [], 0
    anchor_cache = {}
    for path in sorted(rule_files(root)):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        with open(path, encoding="utf-8") as f:
            docs = list(yaml.safe_load_all(f))
        for doc in docs:
            if not doc or doc.get("kind") != "PrometheusRule":
                continue
            for group in doc.get("spec", {}).get("groups", []):
                for rule in group.get("rules", []):
                    if "alert" not in rule:
                        continue
                    count += 1
                    name = rule["alert"]
                    where = f"{rel}: {name}"
                    labels = rule.get("labels") or {}
                    ann = rule.get("annotations") or {}
                    if labels.get("severity") not in SEVERITIES:
                        errors.append(f"{where}: labels.severity must be one of {sorted(SEVERITIES)}")
                    if not SERVICE.match(str(labels.get("service", ""))):
                        errors.append(f"{where}: labels.service is missing or not a lower-case name or a $labels template")
                    if not ann.get("summary"):
                        errors.append(f"{where}: annotations.summary is missing")
                    if not ann.get("description"):
                        warnings.append(f"{where}: annotations.description is missing")
                    url = ann.get("runbook_url", "")
                    if not url.startswith("https://"):
                        errors.append(f"{where}: annotations.runbook_url is missing or not https")
                    elif url.startswith(REPO_URL):
                        target, _, anchor = url[len(REPO_URL):].partition("#")
                        file = os.path.join(root, target)
                        if not os.path.isfile(file):
                            errors.append(f"{where}: runbook {target} does not exist")
                        elif anchor:
                            if file not in anchor_cache:
                                anchor_cache[file] = anchors(file)
                            if anchor not in anchor_cache[file]:
                                errors.append(f"{where}: runbook {target} has no heading for #{anchor}")
    return count, errors, warnings


def main():
    root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), ".."))
    count, errors, warnings = check(root)
    for w in warnings:
        print(f"warning: {w}")
    for e in errors:
        print(f"error: {e}")
    print(f"{count} alerts checked, {len(errors)} errors, {len(warnings)} warnings")
    sys.exit(1 if errors or count == 0 else 0)


if __name__ == "__main__":
    main()
