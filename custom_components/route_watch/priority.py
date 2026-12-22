"""Resolve only the concrete overlaps an administrator has reviewed."""
from collections import defaultdict
import ipaddress

SEPARATE = "__separate__"


def cached_peers(router, sample):
    """The router may retain a previous A record until its own TTL expires."""
    peers = defaultdict(set)
    dynamic = sample["dynamic"] = {}
    bindings = sample["bindings"] = {}
    for policy in router.read("show/object-group/fqdn").get("policy", []):
        if policy.get("policy-name") != "default":
            continue
        for group in policy.get("group", []):
            name = group["group-name"]
            for item in group.get("entry", []):
                host = item.get("fqdn-ace", item.get("fqdn", "")).lower().strip(".")
                if sample["owners"].get(host) != name:
                    parent = (item.get("parent") or "").lower().strip(".")
                    if parent and sample["owners"].get(parent) == name:
                        for value in item.get("ipv4", []):
                            ip = value["address"]
                            if ip in sample["routes"] and value.get("ttl") != 0:
                                dynamic.setdefault(ip, set()).add((name, parent))
                    continue
                for value in item.get("ipv4", []):
                    ip = value["address"]
                    if ip in sample["routes"] and value.get("ttl") != 0:
                        peers[ip].add(host)
                        bindings.setdefault(ip, {})[host] = {
                            "type": item.get("type"), "ttl": value.get("ttl"),
                            "age": value.get("last-updated")}
    return peers


def resolve(sample, groups, labels, choices, owned, cached=None):
    # Stable identities follow DNS rotation, never an unrelated domain on the same IP.
    peers = defaultdict(set)
    for host, ips in sample["dns"].items():
        for ip in ips:
            peers[ip].add(host)
    for ip, hosts in (cached or {}).items():
        if ip in peers:
            peers[ip].update(hosts)
    nets = []
    for group, obj in groups.items():
        for item in obj.get("include", []):
            try:
                net = ipaddress.IPv4Network(item["address"], strict=False)
            except ValueError:
                continue
            if net.prefixlen == 32 and owned.get(str(net.network_address), {}).get("group") == group:
                continue
            nets.append((group, net))

    cases, policies = {}, {}
    for ip, names in peers.items():
        participants = {h: sample["owners"][h] for h in sorted(names)}
        links = set()
        allowed_nets = set()
        for host, owner in participants.items():
            for other, group in participants.items():
                if host >= other or sample["via"][owner] == sample["via"][group]:
                    continue
                key = f"dns|{owner}|{host}|{group}|{other}"
                cases[key] = dict(groups=[owner, group], hosts=[host, other], network=None)
                links.add(key)
            for group, net in nets:
                if group == owner or group not in sample["via"] or net.prefixlen == 32:
                    continue
                if sample["via"][owner] == sample["via"][group] or ipaddress.IPv4Address(ip) not in net:
                    continue
                key = f"net|{owner}|{host}|{group}|{net}"
                cases[key] = dict(groups=[owner, group], hosts=[host], network=str(net))
                links.add(key)
                allowed_nets.add((group, str(net)))
        if not links:
            continue
        votes = {choices.get(k) if choices.get(k) in cases[k]["groups"] else None for k in links}
        # Every cross-exit edge on this IP must have explicit consent.
        separate = all(k.startswith("dns|") and choices.get(k) == SEPARATE for k in links)
        winner = next(iter(votes)) if len(votes) == 1 else None
        policies[ip] = dict(keys=sorted(links), winner=winner, separate=separate, networks=allowed_nets,
                            hosts=participants, want=sample["via"].get(winner))
    sample["policies"] = policies
    sample["cases"] = cases


def want(sample, host, ip):
    return sample.get("policies", {}).get(ip, {}).get("want") or sample["expected"][host]


def signature(sample, ip):
    policy = sample.get("policies", {}).get(ip, {})
    return [policy.get("winner"), *policy.get("keys", [])] if policy else []
