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

from . import DOMAIN, monitor, probe, repair

URL = "/route-watch-assets/panel.js"
PANEL = "route-watch"


async def register(hass):
    await hass.http.async_register_static_paths([
        StaticPathConfig(URL, str(Path(__file__).parent / "panel.js"), False)])
    websocket_api.async_register_command(hass, control)


@websocket_api.websocket_command({
    vol.Required("type"): "route_watch/control",
    vol.Required("action"): vol.In(["get", "refresh", "set", "priority"]),
    vol.Optional("case"): str,
    vol.Optional("group"): str,
    vol.Optional("enabled"): bool,
})
@websocket_api.require_admin
@websocket_api.async_response
async def control(hass, connection, msg):
    runtime = hass.data.get(DOMAIN)
    if runtime is None or runtime.closed:
        connection.send_error(msg["id"], "unavailable", "Монитор отключён")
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
            if runtime.closed or not (reset or (case and group in case["groups"])):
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
        self.enabled = set(entry.options.get("enabled", [])) & entry.data["labels"].keys()
        self.choices = dict(entry.options.get("priorities", {}))
        self.legacy = Path(hass.config.path("packages", "route_watch.yaml"))
        self.flag = Path(hass.config.path("route_watch", "autofix"))
        self.data = {"status": "starting", "groups": entry.data["labels"], "rows": []}
        self.cancel = None
        self.panel = self.closed = False

    async def start(self):
        hass = self.hass
        repair.configure(hass.config.path(".storage", DOMAIN, self.entry.entry_id), self.entry.data)
        await panel_custom.async_register_panel(hass, PANEL, "ha-route-watch",
            sidebar_title="Маршруты VPN", sidebar_icon="mdi:routes",
            module_url=URL + "?v=1.0.2", require_admin=True)
        self.panel = True
        await hass.config_entries.async_forward_entry_setups(self.entry, ["sensor"])
        self.cancel = async_track_time_interval(hass, self.refresh, timedelta(minutes=15))
        self.entry.async_create_background_task(hass, self.refresh(), "Route Watch startup")

    async def blocked(self):
        return (self.hass.states.get("switch.vpn_route_autofix") is not None
                or await self.hass.async_add_executor_job(self.legacy.exists)
                or await self.hass.async_add_executor_job(self.flag.exists))

    async def refresh(self, now=None, *, manual=False):
        async with self.lock:
            if self.closed:
                return
            hass = self.hass
            try:
                source = hass.config_entries.async_get_entry(self.entry.data["router"])
                if (not source or source.disabled_by or source.domain != "keenetic_router_pro"
                        or source.data["host"] != self.entry.data["host"]):
                    raise ValueError("router changed")
                blocked = await self.blocked()
                data = await hass.async_add_executor_job(
                    monitor.poll, probe.Router(source.data), set() if blocked else self.enabled.copy(),
                    self.legacy, manual, self.choices.copy())
                if blocked and not data["blocked"]:
                    data["warnings"].append("Прежний монитор обнаружен. Автокоррекция заблокирована.")
                    data.update(blocked=True, status="alert")
                self.data = data
            except Exception as exc:
                self.data = dict(self.data, status="alert", warnings=["Сбой проверки · " + type(exc).__name__])
            async_dispatcher_send(hass, DOMAIN)
            if not manual:
                if self.data["warnings"]:
                    persistent_notification.async_create(hass, "\n".join(self.data["warnings"][:12]),
                                                         title="Маршруты VPN", notification_id=DOMAIN)
                elif self.data["status"] == "ok":
                    persistent_notification.async_dismiss(hass, DOMAIN)

    def close(self):
        self.closed = True
        if self.cancel:
            self.cancel()
        if self.panel:
            frontend.async_remove_panel(self.hass, PANEL)
