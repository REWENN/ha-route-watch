"""Short NAT scans trigger bounded active checks, never a write based on NAT alone."""
from collections import Counter, defaultdict
import time

from . import monitor, probe, priority

INTERVAL = 10


class Watch:
    def __init__(self):
        self.recent = {}
        self.retry = {}
        self.scans = self.checks = self.logins = 0

    def select(self, router, report, choices, now):
        # Keep no source addresses or ports. An existing connection may still
        # be pinned to its old exit, so it only ever triggers a new measurement.
        flows = {(r["dst"], probe.exit_of(r)) for r in router.read("show/ip/nat")
                 if r.get("protocol") in ("TCP", "UDP") and r.get("dport") == 443
                 and r.get("dst") and r.get("dst-out")}
        self.scans += 1
        fresh = {pair for pair in flows if self.recent.get(pair, 0) <= now}
        names = {r["host"]: r for r in report["rows"]}
        index = defaultdict(dict)
        for host, row in names.items():
            for hit in row["hits"]:
                index[hit["ip"]][host] = hit["want"]
        # A new CDN address can appear between two full DNS snapshots.
        unknown = {ip for ip, _ in fresh if ip not in index}
        if unknown:
            for policy in router.read("show/object-group/fqdn").get("policy", []):
                if policy.get("policy-name") != "default":
                    continue
                for group in policy.get("group", []):
                    for item in group.get("entry", []):
                        host = (item.get("fqdn-ace") or "").lower().strip(".")
                        if host not in names or names[host]["group"] != group["group-name"]:
                            continue
                        for rec in item.get("ipv4", []):
                            if rec["address"] in unknown and rec.get("ttl") != 0:
                                index[rec["address"]][host] = names[host]["want"]
        # A cached overlap may expire after the original connection closes.
        # Retry only previously selected split pairs, never an arbitrary new host.
        suspect = {host for host, row in names.items() if row["status"] == "conflict"
                   and self.retry.get(host, 0) <= now and any(
                       choices.get(key) == priority.SEPARATE for key in row.get("cases", []))}
        for ip, via in fresh:
            for host, target in index.get(ip, {}).items():
                if via != target and self.retry.get(host, 0) <= now:
                    suspect.add(host)
        self.recent = {pair: (now + 60 if pair in fresh else self.recent[pair]) for pair in flows}
        # Probe linked domains together. Never use the passive IP as a probe target.
        neighbors = defaultdict(set)
        for key, choice in choices.items():
            parts = key.split("|")
            if choice and len(parts) == 5 and parts[0] == "dns":
                a, b = parts[2], parts[4]
                if a in names and b in names:
                    neighbors[a].add(b)
                    neighbors[b].add(a)
        focus = set()
        for host in sorted(suspect, key=lambda h: (self.retry.get(h, 0), h)):
            batch = {host}
            todo = [host]
            while todo and len(batch) <= 8:
                linked = neighbors[todo.pop()] - batch
                batch.update(linked)
                todo.extend(linked)
            if len(focus | batch) <= 8:
                focus.update(batch)
                self.retry[host] = now + 60
        return focus

    def run(self, router, report, enabled, legacy, choices):
        start = time.monotonic()
        focus = self.select(router, report, choices, start)
        if focus:
            self.checks += 1
            delta = monitor.poll(router, enabled, legacy, choices=choices, focus=focus, previous=report)
            report = merge(report, delta)
            if not delta["ready"]:
                self.recent.clear()
        self.logins += router.sign_ins
        return dict(report, router_sign_in_attempts=router.sign_ins, watch=dict(scans=self.scans, checks=self.checks, logins=self.logins,
                    at=int(time.time()), elapsed_ms=round((time.monotonic()-start)*1000),
                    domains=len(focus)))


def merge(report, delta):
    if not delta["ready"] or delta["via"] != report["via"]:
        return dict(report, status="alert", ready=False, warnings=report["warnings"] +
                    (delta["warnings"] or ["Быстрая проверка приостановлена до полного опроса"]))
    updates = {r["host"]: r for r in delta["rows"]}
    rows = [updates.get(r["host"], r) for r in report["rows"]]
    rows.sort(key=lambda r: (["conflict","error","ok","empty"].index(r["status"]), r["host"]))
    cases = {**report["cases"], **delta["cases"]}
    active = {key for r in rows for key in r["cases"]}
    counts = Counter({h["ip"]: h["via"] for r in rows for h in r["hits"]}.values())
    warnings = [w for w in report["warnings"] if not any(
        w.startswith("route/" + host + " ·") for host in updates)]
    warnings = list(dict.fromkeys(warnings + delta["warnings"]))[-24:]
    status = "alert" if warnings else "check" if any(r["status"] in ("conflict","error") for r in rows) else "ok"
    return dict(report, rows=rows, counts=dict(counts), cases={k:v for k,v in cases.items() if k in active},
                warnings=warnings, status=status, history=delta["history"], owned=delta["owned"],
                actions=delta["actions"])
