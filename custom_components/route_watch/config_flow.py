"""Choose an existing Keenetic Router Pro instance, lists and interfaces."""
try:
    import probatio as vol
except ImportError:
    import voluptuous as vol
from homeassistant import config_entries

from . import DOMAIN, probe, monitor


def discover(entry):
    router = probe.Router(entry.data)
    router.login()
    return (router.read("object-group/fqdn"), router.read("show/interface"),
            router.read("dns-proxy/route"), router.host)


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        routers = {e.entry_id: e for e in self.hass.config_entries.async_entries("keenetic_router_pro")
                   if not e.disabled_by}
        if not routers:
            return self.async_abort(reason="missing_router")
        errors = {}
        if user_input:
            self.router_id = user_input["router"]
            try:
                self.snapshot = await self.hass.async_add_executor_job(discover, routers[self.router_id])
            except Exception:
                errors["base"] = "cannot_connect"
            else:
                return await self.async_step_lists()
        return self.async_show_form(step_id="user", errors=errors, data_schema=vol.Schema({
            vol.Required("router"): vol.In({k: e.title for k, e in routers.items()})}))

    async def async_step_lists(self, user_input=None):
        groups, interfaces, _, _ = self.snapshot
        errors = {}
        if user_input:
            try:
                config = monitor.select_network(user_input, *self.snapshot)
            except (ValueError, KeyError):
                errors["base"] = "bad_mapping"
            else:
                await self.async_set_unique_id(DOMAIN)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Route Watch", data=dict(config, router=self.router_id))
        lists = {k: g["description"] for k, g in groups.items() if g.get("description")}
        devices = {k: (v.get("description") or k) for k, v in interfaces.items()
                   if k.startswith("Wireguard") and v.get("address") and v.get("state") == "up"}
        if len(lists) < 3 or len(devices) < 2:
            return self.async_abort(reason="missing_lists")
        fields = {}
        for key, label, choices in (("ai", "Нейросети", lists), ("discord", "Discord", lists),
                                    ("vpn", "VPN", lists), ("sg", "Сингапур", devices),
                                    ("lv", "Латвия", devices)):
            default = next((k for k, v in choices.items() if v == label), None)
            required = vol.Required(key, default=default) if default else vol.Required(key)
            fields[required] = vol.In(choices)
        fields[vol.Optional("pc")] = str
        return self.async_show_form(step_id="lists", data_schema=vol.Schema(fields), errors=errors)
