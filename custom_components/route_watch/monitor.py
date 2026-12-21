"""Build domain-level diagnostics from the same snapshot used for corrections."""
import ipaddress
import json
import time
from collections import defaultdict

from . import probe, repair, priority
from .journal import evaluate, save


def select_network(data, groups, interfaces, rules, host):
    keys = [data[k] for k in ("ai", "discord", "vpn")]
    devs = {data["sg"]: "SG", data["lv"]: "LV"}
    if len(set(keys)) != 3 or len(devs) != 2:
        raise ValueError("duplicate selection")
    tunnels = {}
    for device, tag in devs.items():
        iface = interfaces[device]
        if not device.startswith("Wireguard") or iface.get("state") != "up":
            raise ValueError("inactive tunnel")
        tunnels[tag] = str(ipaddress.IPv4Address(iface["address"]))
    if len(set(tunnels.values())) != 2:
        raise ValueError("same interface address")
    for key in keys:
        active = [r for r in rules if r["group"] == key and not r.get("disable")]
        if len(active) != 1 or active[0].get("interface") not in devs or active[0].get("gateway"):
            raise ValueError("ambiguous route")
    config = dict(data, labels={k: groups[k]["description"] for k in keys},
                  devices=devs, tunnels=tunnels, host=host)
    if data.get("pc"):
        pc = ipaddress.IPv4Address(data["pc"])
        if not pc.is_private or pc.is_loopback or pc.is_multicast or pc.is_unspecified:
            raise ValueError("invalid PC")
    return config


def diagnose(sample, groups, owned):
    by_ip = defaultdict(set)
    ranges = []
    for h, ips in sample["dns"].items():
        for ip in ips:
            by_ip[ip].add(h)
    for key, group in groups.items():
        for item in repair.entries(group):
            try:
                net = ipaddress.IPv4Network(item, strict=False)
            except ValueError:
                continue
            ranges.append((key, net))
    rows = []
    for h, want in sample["expected"].items():
        group = sample["owners"][h]
        hits, reasons, keys = [], set(), set()
        for ip in sample["dns"].get(h, []):
            via = sample["routes"].get(ip, "unknown")
            policy = sample.get("policies", {}).get(ip, {})
            keys.update(policy.get("keys", []))
            target = priority.want(sample, h, ip)
            hits.append({"ip": ip, "via": via, "auto": ip in owned, "want": target})
            if via == target:
                continue
            if policy.get("winner"):
                reasons.add("Ожидается приоритет списка «" + repair.LABELS[policy["winner"]] + "»")
                continue
            peers = by_ip[ip].union(policy.get("hosts", {}))
            shared = sorted(other for other in peers if sample["expected"][other] != want)
            if shared:
                reasons.add("Общий IP с " + ", ".join(shared[:4]))
            for key, net in ranges:
                if key != group and ipaddress.IPv4Address(ip) in net:
                    reasons.add(f"Сеть {net} в списке «{repair.LABELS.get(key, key)}»")
        status = ("conflict" if reasons else "error" if any(i["via"] != i["want"] for i in hits)
                  else "ok" if hits else "empty" if h in sample["optional"] else "error")
        rows.append(dict(host=h, group=group, want=want, hits=hits, reasons=sorted(reasons),
                         cases=sorted(keys), status=status))
    order = ["conflict", "error", "ok", "empty"]
    return sorted(rows, key=lambda r: (order.index(r["status"]), r["host"]))


def poll(router, enabled, legacy, manual=False, choices=None):
    now = int(time.time())
    history = repair.BASE / "history.json"
    old = json.loads(history.read_text()) if history.exists() else {}
    warnings, actions, extra = [], [], {}
    groups, issues = {}, []
    if legacy.exists():
        enabled = set()
        warnings.append("Обнаружен прежний пакет. Запись заблокирована до его отключения.")
    try:
        router.login()
        groups = router.read("object-group/fqdn")
        expected, owners, via, issues = repair.targets(groups, router.read("dns-proxy/route"))
        warnings.extend(issues)
        if not expected:
            raise repair.Conflict("Нет активных списков")
        sample = probe.probe(router, expected)
        sample.update(expected=expected, owners=owners, via=via,
                      optional=sorted(set(expected) - set(repair.CORE)))
        owned = json.loads(repair.LEDGER.read_text()) if repair.LEDGER.exists() else {}
        cached = priority.cached_peers(router, sample)
        priority.resolve(sample, groups, repair.LABELS, choices or {}, owned, cached)
        baseline = old.get("dns", {})
        missing = [host for host, ips in sample["dns"].items()
                   if not ips and (host in repair.CORE or baseline.get(host))]
        if missing:
            sample["optional"] = sorted(set(sample["optional"]) - set(missing))
            warnings.append("Нет ответа IPv4 после повторной проверки DNS. Запись приостановлена · "
                            + ", ".join(missing[:6]))
            enabled = set()
        if sample["down"]:
            warnings.append("Недоступен туннель " + ", ".join(sample["down"]))
    except Exception as exc:
        sample = {"error": type(exc).__name__}
        warnings.append("Проверка не завершена · " + type(exc).__name__)
    if enabled and not manual and "error" not in sample and not issues:
        try:
            repair.maintain(router, sample, old, extra, now, actions, warnings, enabled)
        except repair.Conflict as exc:
            warnings.append(str(exc))
        except Exception as exc:
            warnings.append("Сбой автокоррекции · " + type(exc).__name__)
    if repair.PENDING.exists():
        warnings.append("Незавершённая правка. Проверьте журнал операций.")
    state, result = evaluate(sample, old, now)
    state.update(extra)
    owned = json.loads(repair.LEDGER.read_text()) if repair.LEDGER.exists() else {}
    rows = diagnose(sample, groups, owned) if "error" not in sample else []
    for issue in result["confirmed"]:
        warnings.append(issue + " · " + ", ".join(result["problems"][issue][:2]))
    for ip, via, reply in result["voice"]:
        if not reply or via != sample.get("via", {}).get(repair.CORE.get("discord.com"), "LV"):
            warnings.append("Проверьте возможный голосовой канал Discord · " + ip)
    result.update(actions=actions, warnings=warnings)
    # A manual refresh is strictly observational and never confirms a scheduled correction.
    if not manual:
        save(history, state)
    return dict(at=result["at"], groups=repair.LABELS, via=sample.get("via", {}),
                status="alert" if warnings else "check" if result["problems"] else "ok",
                rows=rows, cases=sample.get("cases", {}), counts=result["counts"], warnings=warnings, actions=actions,
                history=[{k: v for k, v in e.items() if k in ("at", "counts", "actions", "warnings")}
                         for e in reversed((old if manual else state).get("history", [])[-12:])],
                voice=result["voice"], owned=owned, blocked=legacy.exists())
