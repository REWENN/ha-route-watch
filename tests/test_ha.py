"""Contract tests with a fake HA host. No Home Assistant installation is touched."""
import asyncio
import importlib
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components import route_watch as component
from custom_components.route_watch import repair


def fake_ha():
    modules = {}
    def module(name, **attrs):
        full = "homeassistant" + ("." + name if name else "")
        obj = ModuleType(full)
        modules[full] = obj
        for key, val in attrs.items():
            setattr(obj, key, val)
        if name:
            parent, _, key = full.rpartition(".")
            setattr(modules[parent], key, obj)
        return obj

    class Flow:
        def __init_subclass__(cls, **kwargs):
            pass

    module("", config_entries=SimpleNamespace(ConfigFlow=Flow))
    module("components")
    module("components.http", StaticPathConfig=lambda *a:a)
    module("components.sensor", SensorEntity=object)
    module("components.panel_custom", async_register_panel=AsyncMock())
    module("components.frontend", async_remove_panel=Mock())
    module("components.persistent_notification", async_create=Mock(), async_dismiss=Mock())
    def admin(func):
        async def wrapper(hass, conn, msg):
            if not conn.user.is_admin:
                conn.send_error(msg["id"],"unauthorized","")
                return
            await func(hass,conn,msg)
        return wrapper
    module("components.websocket_api", websocket_command=lambda schema:lambda f:f,
           require_admin=admin, async_response=lambda f:f, async_register_command=Mock())
    module("helpers")
    module("helpers.dispatcher", async_dispatcher_send=Mock(),async_dispatcher_connect=Mock())
    module("helpers.event", async_track_time_interval=Mock(return_value=Mock()))
    return modules


class Integration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.mods=fake_ha()
        self.enterContext(patch.dict(sys.modules,self.mods))
        self.rt=importlib.import_module("custom_components.route_watch.runtime")
        self.flow=importlib.import_module("custom_components.route_watch.config_flow")
        self.sensor=importlib.import_module("custom_components.route_watch.sensor")
        self.h=Mock(data={})
        self.h.config.path=lambda *a:str(Path(temp.name,*a))
        self.h.states.get.return_value=None
        self.h.http.async_register_static_paths=AsyncMock()
        ce=self.h.config_entries
        ce.async_forward_entry_setups=AsyncMock()
        ce.async_unload_platforms=AsyncMock(return_value=True)
        async def run(fn,*a):
            return fn(*a)
        self.h.async_add_executor_job=run
        self.data={"router":"router-id","host":"192.168.10.2","labels":{"a":"Нейросети","v":"VPN","d":"Discord"},
                   "ai":"a","vpn":"v","discord":"d","tunnels":{"SG":"10.1.0.2","LV":"10.2.0.2"},
                   "devices":{"Wireguard2":"SG","Wireguard3":"LV"}}
        self.entry=Mock(data=self.data,options={},entry_id="id")
        self.entry.async_create_background_task.side_effect=lambda h,coro,title:coro.close()
        self.connection=Mock()
        self.connection.user.is_admin=True
        await component.async_setup(self.h,{})
        await component.async_setup_entry(self.h,self.entry)
        self.runtime=self.h.data["route_watch"]
        self.runtime.data.update(at="now",via={"a":"SG","v":"LV","d":"LV"})

    async def asyncTearDown(self):
        await component.async_unload_entry(self.h,self.entry)
        self.assertNotIn("route_watch",self.h.data)
        self.rt.frontend.async_remove_panel.assert_called_once()

    async def command(self,action="set",group="d",enabled=True):
        await self.rt.control(self.h,self.connection,dict(id=1,action=action,group=group,enabled=enabled))

    async def test_panel_and_frequency(self):
        self.assertTrue(self.rt.panel_custom.async_register_panel.call_args.kwargs["require_admin"])
        self.assertEqual([c.args[2].total_seconds() for c in self.rt.async_track_time_interval.call_args_list],
                         [10,900])
        self.assertFalse(self.runtime.enabled)
        sensor=self.sensor.RouteStatus(self.runtime,"id")
        self.assertNotIn("rows",sensor.extra_state_attributes)
        self.assertFalse(await component.async_setup_entry(self.h,self.entry))

    async def test_admin_analytics(self):
        self.connection.user.is_admin=False
        await self.command(action="analytics")
        self.connection.send_result.assert_not_called()
        self.connection.user.is_admin=True
        async with self.runtime.lock:
            await self.command(action="analytics")
        self.assertEqual(self.connection.send_result.call_args.args[1]["events"],[])

    async def test_scope_and_guards(self):
        self.connection.user.is_admin=False
        await self.command()
        self.assertFalse(self.runtime.enabled)
        self.connection.user.is_admin=True
        await self.command(group="bad")
        await self.command(enabled="true")
        self.assertFalse(self.runtime.enabled)
        await self.command()
        self.assertEqual(self.runtime.enabled,{"d"})
        self.h.config_entries.async_update_entry.assert_called_once_with(self.entry,options={"enabled":["d"]})
        await self.command(enabled=False)
        self.assertFalse(self.runtime.enabled)
        self.h.states.get.return_value=object()
        await self.command()
        self.assertFalse(self.runtime.enabled)

    async def test_busy_and_failure_redaction(self):
        async with self.runtime.lock:
            await self.command()
        self.assertFalse(self.runtime.enabled)
        self.h.config_entries.async_get_entry.side_effect=RuntimeError("secret")
        await self.command(action="refresh")
        self.assertNotIn("secret",str(self.runtime.data))
        self.assertEqual(self.runtime.data["status"],"alert")

    async def test_config_flow(self):
        flow=self.flow.Flow()
        flow.async_show_form=Mock()
        flow.snapshot=({"a":{"description":"Нейросети"},"d":{"description":"Discord"},"v":{"description":"VPN"}},
                       {k:dict(state="up", address=self.data["tunnels"][tag]) for k,tag in repair.DEVICES.items()},
                       [],self.data["host"])
        await flow.async_step_lists()
        schema=flow.async_show_form.call_args.kwargs["data_schema"]
        self.assertEqual(schema({"sg":"Wireguard2","lv":"Wireguard3"})["discord"],"d")

    async def test_choice_scope_persistence_and_reset(self):
        self.runtime.data["cases"]={"collision":{"groups":["a","d"]}}
        self.runtime.refresh=AsyncMock()
        async def choose(group):
            await self.rt.control(self.h,self.connection,dict(id=7,action="priority",case="collision",group=group))
        await choose("v")
        self.assertFalse(self.runtime.choices)
        await choose("d")
        self.runtime.refresh.assert_awaited_once_with(manual=True)
        await self.command(group="a")
        self.entry.options=self.h.config_entries.async_update_entry.call_args.kwargs["options"]
        self.assertEqual(self.rt.Runtime(self.h,self.entry).choices,{"collision":"d"})
        self.runtime.data["cases"]={}
        await choose("")
        self.assertFalse(self.runtime.choices)

    async def test_split_inactive_known_pair_only(self):
        self.runtime.refresh=AsyncMock()
        key="dns|a|ai.example|v|video.example"
        msg=dict(id=11,action="priority",case=key,group="__separate__")
        await self.rt.control(self.h,self.connection,msg)
        self.assertFalse(self.runtime.choices)
        self.runtime.choices[key]="a"
        await self.rt.control(self.h,self.connection,msg)
        self.assertEqual(self.runtime.choices[key],"__separate__")
        self.runtime.refresh.assert_awaited_once_with(manual=True)

    async def test_selected_split_rechecks_on_repeat_only_with_explicit_flag(self):
        key="dns|a|one.example|v|two.example"
        self.runtime.choices[key]="__separate__"
        self.runtime.refresh=AsyncMock()
        await self.rt.control(self.h,self.connection,dict(id=2,action="priority",case=key,
                              group="__separate__",apply_split=True))
        self.runtime.refresh.assert_awaited_once_with(manual=True,split_key=key)

    async def test_shared_client_for_reads_and_writes(self):
        self.h.loop=asyncio.get_running_loop()
        client=SimpleNamespace(_base="http://192.168.10.2:80",_sign_in_attempts=1,
            _rci_get=AsyncMock(return_value={"ok":1}),_rci_post=AsyncMock(return_value=[{"ok":1}]))
        self.h.data["keenetic_router_pro"]={"router-id":{"client":client}}
        source=SimpleNamespace(entry_id="router-id",data=dict(host=self.data["host"],
            port=80,ssl=False,use_challenge_auth=True))
        for _ in range(2):
            router=self.rt.probe.Router(self.h,source)
            result=await asyncio.to_thread(router.read,"show/interface")
            self.assertEqual(result,{"ok":1})
            self.assertEqual(router.sign_ins,0)
            with self.assertRaises(ValueError):
                await asyncio.to_thread(router.read,"system/configuration")
        await asyncio.to_thread(repair.post,router,{"test":{}})
        client._rci_post.assert_awaited_once_with("",[{"test":{}}])
        self.assertEqual(client._rci_get.await_count,2)
        client._base="http://192.168.10.3:80"
        with self.assertRaises(ValueError):
            self.rt.probe.Router(self.h,source)
        self.h.data["keenetic_router_pro"].clear()
        with self.assertRaises(KeyError):
            self.rt.probe.Router(self.h,source)

    async def test_fast_skip_disabled_busy_and_backoff(self):
        self.h.loop=asyncio.get_running_loop()
        self.runtime.data.update(ready=True,counts={},warnings=[])
        self.runtime.router=Mock(side_effect=RuntimeError("private"))
        await self.runtime.tick()
        self.runtime.enabled={"a"}
        async with self.runtime.lock:
            await self.runtime.tick()
        self.runtime.router.assert_not_called()
        await self.runtime.tick()
        await self.runtime.tick()
        self.runtime.router.assert_called_once()
        self.assertEqual(self.runtime.data["watch"]["error"],"RuntimeError")
