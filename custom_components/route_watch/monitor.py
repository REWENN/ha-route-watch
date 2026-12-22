"""Build domain-level diagnostics from the same snapshot used for corrections."""
import ipaddress
import json
import time
from collections import defaultdict

from . import analytics, probe, repair, priority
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
            if policy.get("separate"):
                live = [p for p in policy["hosts"] if sample["via"][sample["owners"][p]] != want
                        and ip in sample["dns"].get(p, [])]
                if live:
                    reasons.add("Общий IP в текущем DNS · " + ", ".join(live))
                else:
                    reasons.add("Пересечение в кэше роутера. " + sample.get("split_notes", {}).get(
                        ip, "Выход пока не подтверждён."))
                continue
            if policy.get("winner"):
                reasons.add("Ожидается приоритет списка «" + repair.LABELS[policy["winner"]] + "»")
                continue
            for owner, parent in sample.get("dynamic", {}).get(ip, ()):
                if sample["via"].get(owner) != want:
                    reasons.add("В кэше другого списка есть поддомен " + parent)
            peers = by_ip[ip].union(policy.get("hosts", {}))
            shared = sorted(other for other in peers if sample["via"][sample["owners"][other]] != want)
            if shared:
                reasons.add("Общий IP с " + ", ".join(shared[:4]))
            for key, net in ranges:
                if key != group and ipaddress.IPv4Address(ip) in net:
                    reasons.add(f"Сеть {net} в списке «{repair.LABELS.get(key, key)}»")
        status = ("conflict" if reasons else "error" if any(i["via"] != i["want"] for i in hits)
                  else "ok" if hits else "empty" if h in sample["optional"] else "error")
        cache = {hit["ip"]: sample.get("bindings", {}).get(hit["ip"], {})
                 for hit in hits if hit["via"] != hit["want"] and hit["ip"] in sample.get("policies", {})}
        rows.append(dict(host=h, group=group, want=want, hits=hits, reasons=sorted(reasons),
                         cases=sorted(keys), status=status, cache=cache))
    order = ["conflict", "error", "ok", "empty"]
    return sorted(rows, key=lambda r: (order.index(r["status"]), r["host"]))


def apply_split(router, key, sample, old, extra, now, actions, warnings, enabled, owned, groups):
    """An explicit panel request can refresh one stale pair, never edit other routes."""
    kind, left, first, right, second = key.split("|")
    if (kind != "dns" or sample["owners"].get(first) != left or sample["owners"].get(second) != right
            or sample["via"][left] == sample["via"][right]):
        raise repair.Conflict("Проверьте списки и активные выходы этой пары")
    hosts = [first, second]
    if not all(sample["dns"].get(h) for h in hosts):
        raise repair.Conflict("Нет полного ответа DNS для обоих доменов")
    if set(sample["dns"][first]) & set(sample["dns"][second]):
        raise repair.Conflict("Общий IP в текущем DNS. Сравните ответы разных DNS-серверов в AdGuard Home. Роутер не изменён.")
    if all(sample["routes"].get(ip) == sample["expected"][h] for h in hosts for ip in sample["dns"][h]):
        actions.append("Оба выхода подтверждены · " + " / ".join(hosts))
        return
    if not {left, right} <= enabled or sample["down"] or repair.PENDING.exists():
        raise repair.Conflict("Обновление недоступно. Проверьте «Авто» обоих списков, туннели и журнал.")
    latest, active = repair.preflight(router, owned)
    if latest != groups or active != sample["active"]:
        raise repair.Conflict("Конфигурация изменилась. Повторите проверку.")
    if not repair.split_stale(router, sample, old, extra, now, actions, warnings, enabled,
                              owned, groups, requested=key) and not warnings:
        warnings.append("Кэш не обновлён. Проверьте срок записи, повторяемость DNS и другие пересечения.")


def poll(router, enabled, legacy, manual=False, choices=None, split_key=None, focus=None, previous=None):
    partial = focus is not None
    now = int(time.time())
    history = repair.BASE / "history.json"
    old = json.loads(history.read_text(encoding="utf-8")) if history.exists() else {}
    prior = old.get("history", [])
    warnings, actions, extra = [], [], {}
    groups, issues, missing = {}, [], []
    if legacy.exists():
        enabled = set()
        warnings.append("Обнаружен прежний пакет. Запись заблокирована до его отключения.")
    try:
        if enabled and not manual and not partial and repair.PENDING.exists():
            pending = json.loads(repair.PENDING.read_text(encoding="utf-8"))
            if pending.get("mode") == "refresh" and pending["group"] in enabled:
                repair.restore_member(router, pending)
                warnings.append("Восстановлена исходная запись после прерванного обновления кэша")
                enabled = set()
        groups = router.read("object-group/fqdn")
        rules = router.read("dns-proxy/route")
        expected, owners, via, issues = repair.targets(groups, rules)
        warnings.extend(issues)
        if not expected:
            raise repair.Conflict("Нет активных списков")
        if partial:
            # Only probe names verified against current router lists.
            if not focus or not set(focus) <= expected.keys() or issues or repair.PENDING.exists():
                raise repair.Conflict("Списки изменились или есть незавершённая правка")
            if previous is not None and (previous["via"] != via or
                    {r["host"]:r["group"] for r in previous["rows"]} != owners):
                raise repair.Conflict("Изменились домены или выходы. Нужна полная проверка.")
            expected = {host: expected[host] for host in sorted(focus)}
        # Resolve protected pairs together before any bulk lookup. Keep all
        # decisions tied to the current list owners, not a previous snapshot.
        early = {}
        for key, selection in (choices or {}).items():
            fields = key.split("|")
            if selection == priority.SEPARATE and len(fields) == 5 and fields[0] == "dns":
                for h in (fields[2], fields[4]):
                    if h in expected:
                        early[h] = expected[h]
        sample = probe.probe(router, {**early, **expected})
        sample.update(expected=expected, owners=owners, via=via, partial=partial,
                      active=[r for r in rules if not r.get("disable")],
                      optional=sorted(set(expected) - set(repair.CORE)))
        owned = json.loads(repair.LEDGER.read_text(encoding="utf-8")) if repair.LEDGER.exists() else {}
        cached = priority.cached_peers(router, sample)
        if partial and previous:
            # Treat a non-refreshed peer as a possible collision. Never infer
            # that a protected IP is free just because the peer is out of scope.
            for row in previous["rows"]:
                if row["host"] not in focus:
                    for hit in row["hits"]:
                        if hit["ip"] in sample["routes"]:
                            cached[hit["ip"]].add(row["host"])
        priority.resolve(sample, groups, repair.LABELS, choices or {}, owned, cached)
        baseline = old.get("dns", {})
        missing = [host for host, ips in sample["dns"].items()
                   if not ips and (partial or host in repair.CORE or baseline.get(host))]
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
    explicit = manual and split_key and (choices or {}).get(split_key) == priority.SEPARATE
    before = {}
    if (explicit or (enabled and not manual)) and "error" not in sample and not issues:
        before = evaluate(sample, old, now)[1]["problems"]
        try:
            if explicit:
                apply_split(router, split_key, sample, old, extra, now, actions, warnings, enabled, owned, groups)
            else:
                repair.maintain(router, sample, old, extra, now, actions, warnings, enabled)
            if sample.get("cache_refreshed"):
                cached = priority.cached_peers(router, sample)
                priority.resolve(sample, groups, repair.LABELS, choices or {}, owned, cached)
        except repair.Conflict as exc:
            warnings.append(str(exc))
        except Exception as exc:
            warnings.append("Сбой автокоррекции · " + type(exc).__name__)
    if repair.PENDING.exists():
        warnings.append("Незавершённая правка. Проверьте журнал операций.")
    state, result = evaluate(sample, old, now)
    state.update(extra)
    owned = json.loads(repair.LEDGER.read_text(encoding="utf-8")) if repair.LEDGER.exists() else {}
    rows = diagnose(sample, groups, owned) if "error" not in sample else []
    for issue in result["confirmed"]:
        warnings.append(issue + " · " + ", ".join(result["problems"][issue][:2]))
    for ip, via, reply in ([] if partial else result["voice"]):
        if not reply or via != sample.get("via", {}).get(repair.CORE.get("discord.com"), "LV"):
            warnings.append("Проверьте возможный голосовой канал Discord · " + ip)
    result.update(actions=actions, warnings=warnings)
    # Never count a button press as scheduled evidence. Record an explicit refresh separately.
    if partial:
        # Only actions, failed writes and cooldowns persist. Never replace the
        # full snapshot, automatic expiry evidence or alarm counters with a subset.
        changed = False
        for field in ("cooldown", "split_wait"):
            if field in extra and extra[field] != old.get(field, {}):
                old[field] = extra[field]
                changed = True
        if actions or changed or repair.PENDING.exists():
            old["history"] = old.get("history", [])[-255:] + [dict(result, fast=True, voice=[])]
            save(history, old)
    elif not manual:
        for field in ("split_wait", "manual_wait", "cooldown"):
            state.setdefault(field, {k: t for k, t in old.get(field, {}).items() if t > now})
        save(history, state)
    elif explicit and "manual_wait" in extra:
        old.update(split_wait=extra["split_wait"], manual_wait=extra["manual_wait"])
        old["history"] = old.get("history", [])[-255:] + [dict(result, manual=True)]
        save(history, old)
    try:
        event = dict(result)
        if partial and previous:
            current = {r["host"]: sorted(h["ip"] for h in r["hits"]) for r in previous["rows"]}
            event["changes"] = evaluate(sample, {"dns": current}, now)[1]["changes"]
        recovered = {k: v for k, v in before.items() if result["problems"].get(k) != v}
        analytics.record(repair.BASE, prior, event, rows,
                         "fast" if partial else "manual" if manual else "full", recovered)
    except Exception as exc:
        warnings.append("Не удалось записать аналитику · " + type(exc).__name__)
    return dict(at=result["at"], groups=repair.LABELS, via=sample.get("via", {}),
                status="alert" if warnings else "check" if result["problems"] else "ok",
                rows=rows, cases=sample.get("cases", {}), counts=result["counts"], warnings=warnings, actions=actions,
                ready=not (issues or "error" in sample or missing or sample.get("down") or repair.PENDING.exists()),
                history=[{k: v for k, v in e.items() if k in ("at", "counts", "actions", "warnings", "fast", "manual")}
                         for e in reversed((old if manual or partial else state).get("history", [])[-12:])],
                voice=result["voice"], owned=owned, blocked=legacy.exists())
