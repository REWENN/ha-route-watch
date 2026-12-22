"""Local measurements for the admin panel, independent of repair evidence."""
from collections import Counter
from contextlib import closing
from datetime import datetime
import json
import sqlite3
import time

DAYS = 30
LIMIT = 8192
PAGE = 15


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _insert(db, event, routes, kind, before):
    stamp = int(datetime.fromisoformat(event["at"]).timestamp())
    info = {k: event.get(k) or {} for k in ("counts", "changes", "problems")}
    info.update(at=event["at"], kind=kind, before=before,
                actions=event.get("actions") or [], warnings=event.get("warnings") or [])
    db.execute("INSERT INTO events (stamp,info,routes) VALUES (?,?,?)",
               (stamp, encode(info), encode(routes)))


def record(folder, prior, event, rows, kind, before):
    folder.mkdir(parents=True, exist_ok=True)
    now = int(datetime.fromisoformat(event["at"]).timestamp())
    # Store only measured public destinations, never raw NAT or voice samples.
    routes = {row["host"]: [[h["ip"], h["want"], h["via"]] for h in row["hits"]]
              for row in rows if row["hits"]}
    with closing(sqlite3.connect(folder / "analytics.db", timeout=2)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, "
                   "stamp INTEGER, info TEXT, routes TEXT)")
        db.execute("CREATE INDEX IF NOT EXISTS by_stamp ON events(stamp)")
        if not db.execute("SELECT 1 FROM events LIMIT 1").fetchone():
            for old in prior:
                _insert(db, old, {}, "archive", {})
        _insert(db, event, routes, kind, before)
        db.execute("DELETE FROM events WHERE stamp < ?", (now - DAYS * 86400,))
        db.execute("DELETE FROM events WHERE id <= (SELECT MAX(id) FROM events) - ?", (LIMIT,))


def query(folder, days=1, search="", category="all", page=0):
    """A page of details plus statistics for all matches in the selected window."""
    result = dict(total=0, issues=0, changes=0, actions=0, top=[], events=[], size=PAGE, services={})
    path = folder / "analytics.db"
    if not path.is_file():
        return result
    start = int(time.time()) - min(DAYS, max(1, days)) * 86400
    term = search.strip().lower()
    top = Counter()
    later = {}
    with closing(sqlite3.connect(path, timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        sql = "SELECT info,routes FROM events WHERE stamp>=?"
        args = [start]
        if term:
            sql += " AND (instr(info,?) OR instr(routes,?))"
            args.extend([term, term])
        for raw, details in db.execute(sql + " ORDER BY id DESC", args):
            item = json.loads(raw)
            failed = {**item["before"], **item["problems"]}
            routes = json.loads(details)
            # Walk backwards through measurements. Count only observed spans
            # between adjacent failures, with a gap limit of one missed scan.
            bad = {key.split("/", 1)[1] for key in failed
                   if key.startswith(("route/", "dns/", "unreachable/", "unknown/"))}
            stamp = int(datetime.fromisoformat(item["at"]).timestamp())
            spans = {}
            for h in routes.keys() | bad:
                dt = later.get(h, stamp) - stamp
                if h in bad and 0 < dt <= 1200:
                    spans[h] = dt
                if h in bad and "route/" + h not in item["before"]:
                    later[h] = stamp
                else:
                    later.pop(h, None)
            flags = dict(issues=bool(failed or item["warnings"]), changes=bool(item["changes"]),
                         actions=bool(item["actions"]))
            if category != "all" and not flags.get(category):
                continue
            if page * PAGE <= result["total"] < (page + 1) * PAGE:
                item["routes"] = routes
                result["events"].append(item)
            result["total"] += 1
            for flag, present in flags.items():
                result[flag] += int(present)
            top.update(bad)
            for host in bad | item["changes"].keys():
                metrics = result["services"].setdefault(host, dict(issues=0, changes=0, fixed=0, seconds=0))
                metrics["issues"] += int(host in bad)
                metrics["changes"] += int(host in item["changes"])
                metrics["seconds"] += spans.get(host, 0)
                if (item["actions"] and "route/" + host in item["before"] and routes.get(host)
                        and all(want == via for _, want, via in routes[host])):
                    metrics["fixed"] += 1
    result["top"] = top.most_common(5)
    return result
