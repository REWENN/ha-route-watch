"""Network probe. All blocking calls run in the HA executor."""
import asyncio
import http.client
import ipaddress
import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack

# One installation, pinned to the addresses chosen during configuration.
ROUTER = None
PC = None
TUNNELS = {}
DOMAINS = {
    "SG": (
        "chatgpt.com", "ab.chatgpt.com", "codex-cloud-backend.chatgpt.com",
        "codex-cloud-environments.chatgpt.com", "api.openai.com", "auth.openai.com",
        "ws.chatgpt.com", "cdn.oaistatic.com", "files.oaiusercontent.com",
        "claude.ai", "api.anthropic.com", "gemini.google.com",
        "aistudio.google.com", "generativelanguage.googleapis.com",
    ),
    "LV": (
        "discord.com", "gateway.discord.gg", "discord.media", "cdn.discordapp.com",
        "media.discordapp.net", "discord.gg", "discordcdn.com",
    ),
}
EXPECTED = {name: route for route, names in DOMAINS.items() for name in names}

class Router:
    def __init__(self, data):
        self.data = data
        self.host = str(ipaddress.IPv4Address(data["host"]))
        if data["port"] != 80 or data["ssl"] or not data.get("use_challenge_auth"):
            raise ValueError("NDW4 over local HTTP required")
        if not any(ipaddress.ip_address(self.host) in ipaddress.ip_network(n)
                   for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
            raise ValueError("Local IPv4 required")
        self.cookie = ""

    def _request(self, path, obj=None):
        conn = http.client.HTTPConnection(self.host, timeout=8)
        try:
            conn.request("GET" if obj is None else "POST", path,
                         None if obj is None else json.dumps(obj).encode(),
                         {"Cookie": self.cookie, "Content-Type": "application/json"})
            response = conn.getresponse()
            if response.getheader("Set-Cookie"):
                self.cookie = response.getheader("Set-Cookie").split(";")[0]
            response.headers.getall = response.headers.get_all
            return response, response.read()
        finally:
            conn.close()

    def login(self):
        # A private module instance keeps the adapter isolated from the running integration.
        import importlib.util
        from custom_components.keenetic_router_pro import ndw4
        spec = importlib.util.spec_from_file_location("ndw4", ndw4.__file__)
        nd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(nd)
        data = self.data
        base = "http://" + self.host
        response, _ = self._request("/auth")
        _, endpoint = nd.parse_offer(response.headers)
        if not endpoint:
            raise RuntimeError("NDW4 unavailable")

        async def transport(session, method, url, payload, cookie, timeout):
            if (method, url) not in (("POST", base + endpoint), ("GET", base + "/auth")):
                raise RuntimeError("Unexpected auth request")
            r, _ = self._request(url[len(base):], payload)
            return r.status, r.headers, self.cookie

        nd._request = transport
        self.cookie = asyncio.run(nd.async_login(None, base, endpoint, data["username"],
                                                data["password"], self.cookie, 8))

    def read(self, path):
        if path not in ("show/ip/nat", "show/interface", "show/last-change",
                        "dns-proxy/route", "object-group/fqdn", "show/object-group/fqdn",
                        "ip/route"):
            raise ValueError("Unsupported request")
        r, body = self._request("/rci/" + path)
        if r.status != 200:
            raise RuntimeError("RCI read failed")
        return json.loads(body)


def connect(addr):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(4)
    try:
        sock.connect((addr, 443))
        return sock
    except OSError:
        sock.close()
        return None


def exit_of(row):
    if not row or not row.get("dst-out"):
        return "unknown"
    return next((k for k, ip in TUNNELS.items() if row["dst-out"] == ip), "other")


def tcp_routes(rows, sources):
    # Never infer egress from a different client's connection to the same IP.
    nat = {(r["src"], r["sport"], r["dst"], r["dport"]): r for r in rows
           if r.get("protocol") == "TCP" and r.get("dport") == 443}
    return {ip: exit_of(nat.get((src, port, ip, 443))) for ip, (src, port) in sources.items()}


def voice_sample(rows):
    # Only hints: no voice call is generated. NAT has no application identity.
    if not PC:
        return []
    seen = set()
    for row in rows:
        if row.get("protocol") != "UDP" or row.get("src") != PC:
            continue
        addr = ipaddress.IPv4Address(row["dst"])
        if (19294 <= row["dport"] <= 19344 and addr.is_global) or (
                addr in ipaddress.IPv4Network("66.22.192.0/18") and row["dport"] >= 50000):
            seen.add((str(addr), exit_of(row), bool(row.get("packets-out"))))
    return sorted(seen)


async def resolve_core(names):
    """HA Core includes aiodns. Use only the router as the DNS server."""
    import aiodns
    names = list(names)
    resolver = aiodns.DNSResolver(nameservers=[ROUTER], timeout=2, tries=2)
    slots = asyncio.Semaphore(4)

    async def lookup(name):
        try:
            if hasattr(resolver, "query_dns"):
                reply = await resolver.query_dns(name, "A")
                values = (rr.data.addr for rr in reply.answer if hasattr(rr.data, "addr"))
            else:
                values = (rr.host for rr in await resolver.query(name, "A"))
            ips = {ipaddress.IPv4Address(value) for value in values}
            return sorted(str(ip) for ip in ips if ip.is_global and not ip.is_multicast)
        except (aiodns.error.DNSError, OSError, ValueError):
            return []

    async def bounded(name):
        async with slots:
            return await lookup(name)

    answers = dict(zip(names, await asyncio.gather(*(bounded(n) for n in names))))
    missing = [name for name in names if not answers[name]]
    if missing:
        await asyncio.sleep(0.5)
        # A second pass through a fresh resolver avoids reusing a cached negative reply.
        resolver = aiodns.DNSResolver(nameservers=[ROUTER], timeout=3, tries=2)
        answers.update(zip(missing, await asyncio.gather(*(bounded(n) for n in missing))))
    return answers


def lookups(names):
    return asyncio.run(resolve_core(names))


def measure(router, ips):
    with ThreadPoolExecutor(6) as pool, ExitStack() as stack:
        if len(ips) > 320:
            raise RuntimeError("Unexpected number of addresses")
        sources = {}
        for ip, sock in zip(ips, pool.map(connect, ips)):
            if sock is not None:
                stack.callback(sock.close)
                sources[ip] = sock.getsockname()
        for delay in (0.4, 1.2):
            time.sleep(delay)
            rows = router.read("show/ip/nat")
            routes = tcp_routes(rows, sources)
            if "unknown" not in routes.values():
                break
    routes.update({ip: "unreachable" for ip in ips if ip not in sources})
    return routes, rows


def probe(router, names=EXPECTED):
    interfaces = router.read("show/interface")
    up = {v.get("address") for v in interfaces.values() if v.get("state") == "up"}
    dns = lookups(names)
    ips = sorted({ip for addrs in dns.values() for ip in addrs})
    routes, rows = measure(router, ips)
    return {"dns": dns, "routes": routes, "voice": voice_sample(rows),
            "down": [k for k, ip in TUNNELS.items() if ip not in up]}
