"""Expose a summary. IPs and individual hosts stay in the admin panel."""
from homeassistant.components.sensor import SensorEntity
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([RouteStatus(hass.data[DOMAIN], entry.entry_id)])


class RouteStatus(SensorEntity):
    _attr_name = "Route Watch"
    _attr_icon = "mdi:routes"
    _attr_should_poll = False

    def __init__(self, runtime, entry_id):
        self.runtime = runtime
        self._attr_unique_id = entry_id + "_status"

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, DOMAIN, self.async_write_ha_state))

    @property
    def native_value(self):
        return self.runtime.data["status"]

    @property
    def extra_state_attributes(self):
        report = self.runtime.data
        return {"checked_at": report.get("at"), "domains": len(report["rows"]),
                "counts": report.get("counts", {}), "warnings": len(report.get("warnings", [])),
                "auto_lists": 0 if report.get("blocked") else len(self.runtime.enabled)}
