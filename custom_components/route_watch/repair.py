"""Bounded IPv4 corrections for the three existing Netcraze lists only."""
import ipaddress
import json
import re
import socket
import ssl
import time
from pathlib import Path

from . import probe, priority
from .journal import save

BASE = LEDGER = PENDING = None
LABELS, DEVICES, CORE = {}, {}, {}


def configure(folder, data):
    global BASE, LEDGER, PENDING, LABELS, DEVICES, CORE
    BASE = Path(folder)
    LEDGER = BASE / "owned.json"
    PENDING = BASE / "pending.json"
    LABELS = dict(data["labels"])
    DEVICES = dict(data["devices"])
    ai, discord, vpn = (data[k] for k in ("ai", "discord", "vpn"))
    CORE = {**{h: ai if via == "SG" else discord for h, via in probe.EXPECTED.items()},
            "www.youtube.com": vpn, "github.com": vpn, "telegram.org": vpn,
            "www.instagram.com": vpn, "www.tiktok.com": vpn}
    probe.ROUTER = data["host"]
    probe.TUNNELS = dict(data["tunnels"])
    probe.PC = data.get("pc")


MAX_OWNED = 32
EXPIRY = 86400


class Conflict(Exception):
    pass


def address(value):
    ip = ipaddress.IPv4Address(value)
    if not ip.is_global or ip.is_multicast or str(ip) != value:
        raise Conflict("Недопустимый IPv4")
    return ip


def domains(group):
    names = set()
    for item in group.get("include", []):
        v = item["address"].lower().strip(".")
        if re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z][a-z0-9-]{1,62}", v):
            names.add(v)
    return names


def targets(groups, rules):
    """Follow the user's active route. Do not change any interface or priority."""
    via, owners, warnings = {}, {}, []
    for group, label in LABELS.items():
        obj = groups.get(group, {})
        links = [r for r in rules if r["group"] == group and not r.get("disable")]
        if (obj.get("description") != label or len(links) != 1
                or links[0].get("interface") not in DEVICES or links[0].get("gateway")):
            warnings.append("Проверьте интерфейс или имя списка «" + label + "»")
            continue
        tag = DEVICES[links[0]["interface"]]
        via[group] = tag
        parents = domains(obj)
        hosts = parents | {h for h, g in CORE.items() if g == group
                           and any(h == p or h.endswith("." + p) for p in parents)}
        for host in sorted(hosts):
            if host in owners and owners[host] != group:
                warnings.append("Домен в нескольких списках: " + host)
            owners[host] = group
    expected = {h: via[g] for h, g in owners.items()}
    return expected, owners, via, warnings


def candidates(sample):
    result = {}
    for h, want in sample["expected"].items():
        for ip in sample["dns"].get(h, []):
            address(ip)
            actual = sample["routes"].get(ip)
            if actual in {"SG", "LV", "other"} and actual != priority.want(sample, h, ip):
                result.setdefault(ip, []).append(h)
    return result


def entries(group):
    return {e["address"].removesuffix("/32") for e in group.get("include", [])}


def preflight(router, owned):
    groups = router.read("object-group/fqdn")
    rules = router.read("dns-proxy/route")
    expected, owners, via, problems = targets(groups, rules)
    if problems or not expected:
        raise Conflict("Проверьте три ручных списка и их активные правила")
    ifaces = router.read("show/interface")
    for rule in rules:
        if rule.get("disable") or rule["group"] not in LABELS:
            continue
        device = rule["interface"]
        iface = ifaces.get(device, {})
        if iface.get("address") != probe.TUNNELS[DEVICES[device]] or iface.get("state") != "up":
            raise Conflict("Интерфейс изменился или отключён: " + device)
    for ip, row in owned.items():
        if row["group"] not in LABELS or ip not in entries(groups[row["group"]]):
            raise Conflict("Ручное изменение автоматической записи " + ip)
    return groups, [r for r in rules if not r.get("disable")]


def check_ip(router, sample, groups, active, ip, group_id, host):
    addr = address(ip)
    expected, owners, via, issues = targets(groups, active)
    policy = sample.get("policies", {}).get(ip, {})
    winner = policy.get("winner")
    tag = priority.want(sample,host,ip)
    if (issues or via != sample["via"] or owners.get(host) != sample["owners"][host]
            or (winner or owners.get(host)) != group_id or via.get(group_id) != tag):
        raise Conflict("Изменился маршрут домена")
    if winner:
        for h,g in policy["hosts"].items():
            if owners.get(h) != g:
                raise Conflict("Изменился состав пересечения")
        for g, net in policy["networks"]:
            if net not in entries(groups[g]):
                raise Conflict("Изменилась ручная подсеть")
    elif any(ip in ips and sample["owners"][h] != group_id for h, ips in sample["dns"].items()):
        raise Conflict("Общий IP у разных списков")
    for name, group in groups.items():
        if group.get("exclude"):
            raise Conflict("Обнаружены ручные исключения")
        for value in entries(group):
            try:
                net = ipaddress.ip_network(value, strict=False)
            except ValueError:
                parent = value.lower().strip(".")
                if (host == parent or host.endswith("." + parent)) and name != sample["owners"][host]:
                    raise Conflict("Домен есть в другом ручном списке")
            else:
                if addr in net:
                    if winner and net.prefixlen < 32 and (name, str(net)) in policy["networks"]:
                        continue
                    raise Conflict("Ручная сеть " + value + " в " + name)
    for row in router.read("ip/route"):
        network = ipaddress.ip_network(row["destination"], strict=False)
        if network.prefixlen and addr in network:
            raise Conflict("Есть статический маршрут")
    confirmed_peers = set()
    for live in router.read("show/object-group/fqdn")["policy"]:
        for group in live.get("group", []):
            name = group["group-name"]
            for entry in group.get("entry", []):
                if any(v["address"] == ip and v.get("ttl") != 0 for v in entry.get("ipv4", [])):
                    peer = entry.get("fqdn-ace", entry.get("fqdn","")).strip(".").lower()
                    if winner and live["policy-name"] == "default" and policy["hosts"].get(peer) == name:
                        confirmed_peers.add(peer)
                        continue
                    if name == group_id and live["policy-name"] == "default":
                        continue
                    raise Conflict("Конфликт с активным списком " + name)
    if winner:
        for peer in policy["hosts"]:
            if ip not in sample["dns"].get(peer, []) and peer not in confirmed_peers:
                raise Conflict("Пересечение в кэше роутера истекло")


def confirm(host, ip):
    if ip not in probe.lookups([host])[host]:
        raise Conflict("DNS уже изменился")
    # Prevent routing an arbitrary address from an unverified DNS reply.
    context = ssl.create_default_context()
    with socket.create_connection((ip, 443), timeout=5) as sock:
        with context.wrap_socket(sock, server_hostname=host):
            pass


def post(router, body):
    response, raw = router._request("/rci/", [body])
    if response.status != 200 or b'"error"' in raw or not json.loads(raw):
        raise RuntimeError("RCI write failed")


def edit(router, group, ip, add):
    if group not in LABELS:
        raise Conflict("Недопустимый список")
    address(ip)
    item = {"address": ip}
    if not add:
        item["no"] = True
    post(router, {"object-group": {"fqdn": {group: {"include": [item]}}}})


def commit(router):
    post(router, {"system": {"configuration": {"save": {}}}})
    for _ in range(10):
        time.sleep(1)
        if router.read("show/last-change")["fail-safe"]["unsaved"] is False:
            return
    raise RuntimeError("Save timeout")


def rollback(router, owned, change):
    group, ip = change["group"], change["ip"]
    if group not in LABELS:
        raise Conflict("Недопустимый список")
    current = router.read("object-group/fqdn")[group]
    if current.get("description") != LABELS[group]:
        raise Conflict("Список изменён во время операции")
    original = json.loads((BASE / "before-change.json").read_text())
    if (ip in entries(original[group]) and owned.get(ip, {}).get("group") != group):
        raise Conflict("Адрес не принадлежит монитору")
    if entries(current) - {ip} != entries(original[group]) - {ip}:
        raise Conflict("Ручные изменения в списке, требуется проверка")
    if ip in entries(current):
        edit(router, group, ip, False)
    after = router.read("object-group/fqdn")[group]
    if ip in entries(after):
        raise RuntimeError("Rollback failed")
    commit(router)
    owned.pop(ip, None)
    save(LEDGER, owned)
    PENDING.unlink()


def change_one(router, owned, group, ip, now, host=None, tag=None, sample=None):
    """Only add an absent address, only withdraw one recorded as ours."""
    adding = host is not None
    address(ip)
    if group not in LABELS or (not adding and owned.get(ip, {}).get("group") != group):
        raise Conflict("Отказ от изменения ручной записи")
    if router.read("show/last-change")["fail-safe"]["unsaved"] is not False:
        raise Conflict("В роутере есть несохранённые правки")
    groups, active = preflight(router, owned)
    if adding:
        expected, owners, _, _ = targets(groups, active)
        if sample is not None:
            check_ip(router, sample, groups, active, ip, group, host)
        elif expected.get(host) != tag or owners.get(host) != group:
            raise Conflict("Изменилась исходная запись")
        if ip in entries(groups[group]):
            raise Conflict("Изменилась исходная запись")
    change = {"group": group, "ip": ip}
    target = dict(owned)
    if adding:
        target[ip] = {"group": group, "last": now, "host": host,
                      "policy": priority.signature(sample or {}, ip)}
    else:
        target.pop(ip)
    save(BASE / "before-change.json", groups)
    save(PENDING, change)
    try:
        edit(router, group, ip, adding)
        after, _ = preflight(router, target)
        if entries(after[group]) != (entries(groups[group]) ^ {ip}):
            raise Conflict("Список изменён во время операции")
        if adding:
            time.sleep(1)
            if probe.measure(router, [ip])[0].get(ip) != tag:
                raise Conflict("Новый маршрут не сработал, запись снята")
        commit(router)
        preflight(router, target)
        save(LEDGER, target)
        PENDING.unlink()
    except Exception:
        rollback(router, owned, change)
        raise


def maintain(router, sample, old, state, now, actions, warnings, enabled):
    owned = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    if PENDING.exists():
        pending = json.loads(PENDING.read_text())
        if pending["group"] not in enabled:
            raise Conflict("Незавершённая правка в отключённом списке")
        rollback(router, owned, pending)
        warnings.append("Незавершённое изменение снято")
        return
    if "error" in sample or sample["down"]:
        return
    groups, active = preflight(router, owned)
    bad = candidates(sample)
    evidence = {}
    for ip, hosts in bad.items():
        policy = sample.get("policies", {}).get(ip, {})
        if policy and not policy["winner"]:
            continue
        for host in hosts:
            group = policy.get("winner") or sample["owners"][host]
            if group in enabled:
                evidence.setdefault(ip, []).append([host, group, priority.signature(sample, ip)])
    state["evidence"] = evidence
    state["owners"] = sample["owners"]
    state["via"] = sample["via"]
    state["cooldown"] = {ip: t for ip, t in old.get("cooldown", {}).items() if t > now}
    for ip, row in owned.items():
        group = row["group"]
        if group not in enabled:
            continue
        seen = {sample["owners"][h] for h, ips in sample["dns"].items() if ip in ips}
        scope = row.get("policy", [])
        if scope:
            removed = scope != priority.signature(sample, ip)
        else:
            removed = sample["owners"].get(row["host"]) != group or bool(seen - {group})
        expired = not seen and sample["dns"].get(row["host"]) and now - row["last"] >= EXPIRY
        if removed or expired:
            change_one(router, owned, group, ip, now)
            actions.append("Снято исключение " + ip)
            return
        if seen:
            row["last"] = now
    if owned:
        save(LEDGER, owned)
    if not 600 <= now - old.get("at", 0) <= 2700 or old.get("via") != sample["via"]:
        return
    previous = old.get("evidence", {})
    prior = [item for values in previous.values() for item in values]
    for ip in sorted(evidence, key=lambda x: x not in previous):
        common = [item for item in evidence[ip] if item in prior]
        if not common or ip in owned or ip in state["cooldown"]:
            continue
        if len(owned) >= MAX_OWNED:
            raise Conflict("Лимит автоматических адресов")
        host, group, scope = common[0]
        tag = sample["via"][group]
        if group not in enabled or old.get("owners", {}).get(host) != sample["owners"][host]:
            continue
        if sum(r["host"] == host for r in owned.values()) >= 4:
            if host not in state.setdefault("limited", []):
                state["limited"].append(host)
                warnings.append(host + " · лимит четырёх автоматических IP")
            continue
        try:
            check_ip(router, sample, groups, active, ip, group, host)
        except Conflict as exc:
            state["cooldown"][ip] = now + 3600
            warnings.append(f"{host} {ip} — {exc}")
            continue
        try:
            confirm(host, ip)
            for peer in sample.get("policies", {}).get(ip, {}).get("hosts", {}):
                if peer != host and ip in sample["dns"].get(peer, []) and ip not in probe.lookups([peer])[peer]:
                    raise Conflict("Изменились общие адреса DNS")
            if probe.measure(router, [ip])[0].get(ip) not in ({"SG", "LV", "other"} - {tag}):
                continue
            change_one(router, owned, group, ip, now, host, tag, sample)
        except Conflict as exc:
            state["cooldown"][ip] = now + 3600
            if str(exc).startswith(("DNS", "Изменились общие")) and not PENDING.exists():
                warnings.append(host + " · " + str(exc))
                continue
            raise
        except Exception:
            state["cooldown"][ip] = now + 3600
            raise
        sample["routes"][ip] = tag
        actions.append(f"{LABELS[group]} · {host} {ip} → {tag}")
        return
