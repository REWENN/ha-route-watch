"""Route Watch for Home Assistant. One router per HA instance."""
DOMAIN = "route_watch"


async def async_setup(hass, config):
    from .runtime import register
    await register(hass)
    return True


async def async_setup_entry(hass, entry):
    from .runtime import Runtime
    if DOMAIN in hass.data:
        return False
    runtime = Runtime(hass, entry)
    hass.data[DOMAIN] = runtime
    try:
        await runtime.start()
    except BaseException:
        hass.data.pop(DOMAIN, None)
        runtime.close()
        raise
    return True


async def async_unload_entry(hass, entry):
    runtime = hass.data[DOMAIN]
    async with runtime.lock:
        if not await hass.config_entries.async_unload_platforms(entry, ["sensor"]):
            return False
        runtime.close()
        hass.data.pop(DOMAIN)
        return True
