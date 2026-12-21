"""Bounded history with atomic replacement."""
import json
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .probe import EXPECTED
from .priority import want


def evaluate(sample, old, now):
    dns = dict(old.get("dns", {}))
    problems, changes = {}, {}
    paths = sample.get("routes", {})
    if "error" in sample:
        problems["probe"] = [sample["error"]]
    else:
        for tunnel in sample["down"]:
            problems["tunnel/" + tunnel] = ["down"]
        for host, wanted in sample.get("expected", EXPECTED).items():
            current = sorted(set(sample["dns"].get(host, [])))
            if not current:
                if host not in sample.get("optional", ()):
                    problems["dns/" + host] = ["no A record"]
                continue  # A failed lookup cannot replace the last successful baseline.
            if host in dns and current != dns[host]:
                changes[host] = {"added": sorted(set(current) - set(dns[host])),
                                 "removed": sorted(set(dns[host]) - set(current))}
            dns[host] = current
            for ip in current:
                actual = paths.get(ip, "unknown")
                target = want(sample, host, ip)
                if actual != target:
                    kind = actual if actual in ("unknown", "unreachable") else "route"
                    problems.setdefault(kind + "/" + host, []).append(
                        f"{ip} {actual} (expected {target})")

    # Keep possible voice flows separate: a UDP port is not proof of process identity.
    voice = sample.get("voice", [])
    recent = 0 <= now - old.get("at", 0) <= 45 * 60
    previous = old.get("streaks", {}) if recent else {}
    streaks = {key: previous.get(key, 0) + 1 for key in problems}
    confirmed = sorted(key for key, count in streaks.items() if count >= 2)
    counts = dict(Counter(paths.values()))
    entry = {"at": datetime.fromtimestamp(now, timezone.utc).isoformat(),
             "counts": counts, "changes": changes, "problems": problems,
             "confirmed": confirmed, "voice": voice}
    history = old.get("history", [])[-255:] + [entry]
    state = {"version": 1, "at": now, "dns": dns, "streaks": streaks,
             "history": history}
    return state, entry


def save(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        staging = Path(tmp.name)
    try:
        staging.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)
