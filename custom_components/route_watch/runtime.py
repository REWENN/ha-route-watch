"""Admin-only controls and a single serialized scheduled job."""
import asyncio
from datetime import timedelta
from pathlib import Path

try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
from homeassistant.components import frontend, panel_custom, persistent_notification, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval

from . import DOMAIN, analytics, monitor, probe, repair, priority, watch

URL = "/route-watch-assets/panel.js"
PANEL = "route-watch"


async def register(hass):
    await hass.http.async_register_static_paths([
        StaticPathConfig(URL, str(Path(__file__).parent / "panel.js"), False)])
    websocket_api.async_register_command(hass, control)


@websocket_api.websocket_command({
    vol.Required("type"): "route_watch/control",
    vol.Required("action"): vol.In(["get", "refresh", "set", "priority", "analytics"]),
    vol.Optional("days"): vol.In([1, 7, 30]),
    vol.Optional("search"): str,
    vol.Optional("category"): vol.In(["all", "issues", "changes", "actions"]),
    vol.Optional("page"): int,
    vol.Optional("case"): str,
    vol.Optional("group"): str,
    vol.Optional("enabled"): bool,
    vol.Optional("apply_split"): bool,
})
@websocket_api.require_admin
@websocket_api.async_response
async def control(hass, connection, msg):
    runtime = hass.data.get(DOMAIN)
    if runtime is None or runtime.closed:
        connection.send_error(msg["id"], "unavailable", "Монитор отключён")
        return
    if msg["action"] == "analytics":
        if len(msg.get("search", "")) > 253 or not 0 <= msg.get("page", 0) <= analytics.LIMIT:
            connection.send_error(msg["id"], "invalid", "Проверьте фильтры журнала")
            return
        async with runtime.analytics_lock:
            try:
                result = await hass.async_add_executor_job(
                    analytics.query, repair.BASE, msg.get("days", 1), msg.get("search", ""),
                    msg.get("category", "all"), msg.get("page", 0))
            except Exception:
                connection.send_error(msg["id"], "read_failed", "Не удалось прочитать журнал")
                return
        connection.send_result(msg["id"], result)
        return
    if msg["action"] != "get" and runtime.lock.locked():
        connection.send_error(msg["id"], "busy", "Проверка уже идёт")
        return
    if msg["action"] == "refresh":
        await runtime.refresh(manual=True)
    elif msg["action"] == "priority":
        async with runtime.lock:
            key, group = msg.get("case"), msg.get("group")
            case = runtime.data.get("cases", {}).get(key)
            reset = group == "" and key in runtime.choices
            split = (group == priority.SEPARATE and isinstance(key, str) and key.startswith("dns|")
                     and (case or key in runtime.choices))
            if runtime.closed or not (reset or split or (case and group in case["groups"])):
                connection.send_error(msg["id"], "invalid", "Обновите список конфликтов")
                return
            updated = dict(runtime.choices)
            if reset:
                del updated[key]
            else:
                updated[key] = group
            hass.config_entries.async_update_entry(runtime.entry, options={
                "enabled": sorted(runtime.enabled), "priorities": updated})
            runtime.choices = updated
        if split and msg.get("apply_split") is True:
            await runtime.refresh(manual=True, split_key=key)
        else:
            await runtime.refresh(manual=True)
    elif msg["action"] == "set":
        async with runtime.lock:
            if runtime.closed or msg.get("group") not in repair.LABELS or type(msg.get("enabled")) is not bool:
                connection.send_error(msg["id"], "invalid", "Некорректный список")
                return
            if msg["enabled"] and await runtime.blocked():
                connection.send_error(msg["id"], "legacy", "Сначала отключите прежний пакет")
                return
            if msg["enabled"] and (not runtime.data.get("at") or
                                   not runtime.data.get("via", {}).get(msg["group"])):
                connection.send_error(msg["id"], "inactive", "Нет подтверждённого активного маршрута")
                return
            updated = set(runtime.enabled)
            (updated.add if msg["enabled"] else updated.discard)(msg["group"])
            options = {"enabled": sorted(updated)}
            if runtime.choices:
                options["priorities"] = runtime.choices
            hass.config_entries.async_update_entry(runtime.entry, options=options)
            runtime.enabled = updated
            async_dispatcher_send(hass, DOMAIN)
    connection.send_result(msg["id"], dict(runtime.data, enabled=sorted(runtime.enabled),
                                           priorities=runtime.choices))


class Runtime:
    def __init__(self, hass, entry):
        self.hass, self.entry = hass, entry
        self.lock = asyncio.Lock()
        self.analytics_lock = asyncio.Lock()
        self.enabled = set(entry.options.get("enabled", [])) & entry.data["labels"].keys()
        self.choices = dict(entry.options.get("priorities", {}))
        self.legacy = Path(hass.config.path("packages", "route_watch.yaml"))
        self.flag = Path(hass.config.path("route_watch", "autofix"))
        self.data = {"status": "starting", "groups": entry.data["labels"], "rows": []}
        self.cancel = self.stop_watch = None
        self.watcher = watch.Watch()
        self.pause_until = 0
        self.panel = self.closed = False

    async def start(self):
        hass = self.hass
        repair.configure(hass.config.path(".storage", DOMAIN, self.entry.entry_id), self.entry.data)
        await panel_custom.async_register_panel(hass, PANEL, "ha-route-watch",
            sidebar_title="Маршруты VPN", sidebar_icon="mdi:routes",
            module_url=URL + "?v=1.1.0", require_admin=True)
        self.panel = True
        await hass.config_entries.async_forward_entry_setups(self.entry, ["sensor"])
        self.stop_watch = async_track_time_interval(hass, self.tick, timedelta(seconds=watch.INTERVAL))
        self.cancel = async_track_time_interval(hass, self.refresh, timedelta(minutes=15))
        self.entry.async_create_background_task(hass, self.refresh(), "Route Watch startup")

    async def blocked(self):
        return (self.hass.states.get("switch.vpn_route_autofix") is not None
                or await self.hass.async_add_executor_job(self.legacy.exists)
                or await self.hass.async_add_executor_job(self.flag.exists))

    def router(self):
        source = self.hass.config_entries.async_get_entry(self.entry.data["router"])
        if (not source or source.disabled_by or source.domain != "keenetic_router_pro"
                or source.data["host"] != self.entry.data["host"]):
            raise ValueError("router changed")
        return probe.Router(self.hass, source)

    async def tick(self, now=None):
        if (self.closed or self.lock.locked() or not self.enabled or not self.data.get("ready")
                or self.data.get("blocked") or self.hass.loop.time() < self.pause_until):
            return
        async with self.lock:
            try:
                if await self.blocked():
                    self.data.update(blocked=True)
                    return
                previous = self.data
                self.data = await self.hass.async_add_executor_job(
                    self.watcher.run, self.router(), previous, self.enabled.copy(),
                    self.legacy, self.choices.copy())
                if (previous["status"] != self.data["status"] or previous["counts"] != self.data["counts"]
                        or previous["warnings"] != self.data["warnings"]):
                    async_dispatcher_send(self.hass, DOMAIN)
                if repair_needed := [w for w in self.data["warnings"] if "Незавершённая правка" in w]:
                    persistent_notification.async_create(self.hass, repair_needed[0],
                                                         title="Маршруты VPN", notification_id=DOMAIN)
            except Exception as exc:
                self.pause_until = self.hass.loop.time() + 60
                self.data["watch"] = dict(error=type(exc).__name__)

    async def refresh(self, now=None, *, manual=False, split_key=None):
        async with self.lock:
            if self.closed:
                return
            hass = self.hass
            try:
                blocked = await self.blocked()
                router = self.router()
                data = await hass.async_add_executor_job(
                    monitor.poll, router, set() if blocked else self.enabled.copy(),
                    self.legacy, manual, self.choices.copy(), split_key)
                data["router_sign_in_attempts"] = router.sign_ins
                if "watch" in self.data:
                    data["watch"] = self.data["watch"]
                if blocked and not data["blocked"]:
                    data["warnings"].append("Прежний монитор обнаружен. Автокоррекция заблокирована.")
                    data.update(blocked=True, status="alert")
                self.data = data
            except Exception as exc:
                self.data = dict(self.data, status="alert", ready=False, warnings=["Сбой проверки · " + type(exc).__name__])
            async_dispatcher_send(hass, DOMAIN)
            if not manual:
                if self.data["warnings"]:
                    persistent_notification.async_create(hass, "\n".join(self.data["warnings"][:12]),
                                                         title="Маршруты VPN", notification_id=DOMAIN)
                elif self.data["status"] == "ok":
                    persistent_notification.async_dismiss(hass, DOMAIN)

    def close(self):
        self.closed = True
        if self.stop_watch:
            self.stop_watch()
        if self.cancel:
            self.cancel()
        if self.panel:
            frontend.async_remove_panel(self.hass, PANEL)
