import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.route_watch import repair as r, monitor, watch

AI, DISCORD, VPN = "a", "d", "v"
DATA = {"host":"192.168.10.2", "labels":{AI:"Нейросети", DISCORD:"Discord", VPN:"VPN"},
        "devices":{"Wireguard2":"SG","Wireguard3":"LV"}, "ai":AI, "discord":DISCORD, "vpn":VPN,
        "sg":"Wireguard2", "lv":"Wireguard3", "tunnels":{"SG":"10.1.0.2","LV":"10.2.0.2"}}

IP = "8.47.69.5"
HOSTS = {DISCORD: "discord.com", AI: "chatgpt.com", VPN: "github.com"}


class Router:
    def __init__(self):
        self.login = lambda: None
        self.groups = {g: {"description": label, "include": [{"address": HOSTS[g]}]}
                       for g, label in r.LABELS.items()}
        self.rules = [{"group": g, "interface": "Wireguard2" if g == AI else "Wireguard3"}
                      for g in HOSTS]
        self.edits = []
        self.dirty = False

    def read(self, path):
        return copy.deepcopy({
            "show/interface": {n: {"state": "up", "address": r.probe.TUNNELS[t]}
                               for n, t in r.DEVICES.items()},
            "object-group/fqdn": self.groups,
            "dns-proxy/route": self.rules,
            "show/last-change": {"fail-safe": {"unsaved": self.dirty}},
            "show/object-group/fqdn": {"policy": []}, "ip/route": [],
        }[path])

    def post(self, batch):
        if "system" in batch[0]:
            self.dirty = False
        else:
            fqdn = batch[0]["object-group"]["fqdn"]
            group, = fqdn
            val, = fqdn[group]["include"]
            assert val["address"] in (IP, "github.com")
            self.edits.append((group, val.get("no", False)))
            if val.get("no"):
                self.groups[group]["include"].remove({"address": val["address"]})
            else:
                self.groups[group]["include"].append(val)
            self.dirty = val["address"] == IP or bool(val.get("no"))
        return [{"ok":True}]


class RepairTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base = Path(temp.name)
        self.base = base
        r.configure(base, DATA)
        for key, value in (("BASE", base), ("PENDING", base / "pending.json"),
                           ("LEDGER", base / "ledger.json"), ("confirm", lambda h, ip: None)):
            p = patch.object(r, key, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(r.time, "sleep")
        p.start()
        self.addCleanup(p.stop)
        self.router = Router()

    def sample(self, group):
        expected, owners, via, _ = r.targets(self.router.groups, self.router.rules)
        return dict(dns={HOSTS[group]: [IP]}, expected=expected, owners=owners, via=via,
                    down=[], routes={IP: "other"})

    def once(self, group, success=True):
        sample = self.sample(group)
        target = sample["via"][group] if success else "other"
        with patch.object(r.probe, "measure", side_effect=[({IP: "other"}, []), ({IP: target}, [])]):
            warnings = []
            r.maintain(self.router, sample, {}, {}, 1000, [], warnings, set(HOSTS))
            return warnings

    def test_neural_networks(self):
        self.once(AI)
        self.assertEqual(self.router.edits, [(AI, False)])
        self.assertEqual(json.loads(r.LEDGER.read_text())[IP]["group"], AI)
        self.assertFalse(r.PENDING.exists())

    def test_discord(self):
        self.once(DISCORD)
        self.assertEqual(self.router.edits, [(DISCORD, False)])

    def test_vpn_respects_selected_interface(self):
        self.router.rules[-1]["interface"] = "Wireguard2"
        self.assertEqual(self.sample(VPN)["via"][VPN], "SG")
        self.once(VPN)
        self.assertEqual(self.router.edits, [(VPN, False)])

    def test_rollback_on_wrong_exit(self):
        original = copy.deepcopy(self.router.groups)
        with self.assertRaises(r.Conflict):
            self.once(AI, False)
        self.assertEqual(self.router.groups, original)
        self.assertFalse(r.PENDING.exists())

    def test_manual_range(self):
        self.router.groups[VPN]["include"].append({"address": "8.47.69.0/24"})
        self.assertIn("8.47.69.0/24", self.once(AI)[0])
        self.assertFalse(self.router.edits)

    def test_cannot_delete_manual(self):
        self.router.groups[VPN]["include"].append({"address": IP})
        with self.assertRaises(r.Conflict):
            r.change_one(self.router, {}, VPN, IP, 10)
        self.assertFalse(self.router.edits)

    def test_route_recovers_during_confirmation(self):
        with patch.object(r.probe,"measure",return_value=({IP:"SG"},[])):
            r.maintain(self.router,self.sample(AI),{},{},1000,[],[],set(HOSTS))
        self.assertFalse(self.router.edits)

    def test_existing_cooldown_survives_immediate_mode(self):
        state={}
        r.maintain(self.router,self.sample(AI),{"cooldown":{IP:1400}},state,1100,[],[],{AI})
        self.assertFalse(self.router.edits)
        self.assertEqual(state["cooldown"],{IP:1400})

    def test_no_commit_of_manual_edits(self):
        self.router.dirty = True
        with self.assertRaises(r.Conflict):
            self.once(VPN)
        self.assertFalse(self.router.edits)

    def test_expiry_own_ip_only(self):
        self.once(DISCORD)
        sample = self.sample(DISCORD)
        sample["dns"]["discord.com"] = ["162.159.128.233"]
        r.maintain(self.router, sample, {}, {}, 100000, [], [], set(HOSTS))
        self.assertEqual(self.router.edits, [(DISCORD, False), (DISCORD, True)])
        self.assertEqual(r.entries(self.router.groups[DISCORD]), {"discord.com"})


    def test_select_and_validate(self):
        opts = {k:DATA[k] for k in ("ai","discord","vpn","sg","lv")}
        args = (self.router.groups, self.router.read("show/interface"), self.router.rules, DATA["host"])
        self.assertEqual(monitor.select_network(opts, *args), DATA)
        for changes in [{"ai":VPN},{"sg":"Wireguard3"},{"pc":"not an ip"}]:
            with self.assertRaises(ValueError):
                monitor.select_network(dict(opts, **changes), *args)
        self.router.rules.append(self.router.rules[0])
        with self.assertRaises(ValueError):
            monitor.select_network(opts, *args)

    def test_shared_ip_blocks_edits_and_explains(self):
        s = self.sample(DISCORD)
        s["dns"]["chatgpt.com"] = [IP]
        s["routes"][IP] = "SG"
        s["optional"] = []
        rows = monitor.diagnose(s, self.router.groups, {})
        self.assertEqual(rows[0]["status"], "conflict")
        self.assertIn("chatgpt.com", rows[0]["reasons"][0])
        with self.assertRaises(r.Conflict):
            r.check_ip(self.router,s,self.router.groups,self.router.rules,IP,DISCORD,"discord.com")

    def test_scope_only_selected_list(self):
        s = self.sample(VPN)
        first = {"at":1000}
        r.maintain(self.router,s,{},first,1000,[],[],{AI})
        r.maintain(self.router,s,first,{},1900,[],[],{DISCORD})
        self.assertFalse(self.router.edits)

    def test_legacy_guard_and_read_only_manual(self):
        legacy = self.base / "old.yaml"
        legacy.touch()
        with patch.object(r.probe,"probe",return_value=self.sample(AI)), patch.object(r,"maintain") as fn:
            report = monitor.poll(self.router, {AI}, legacy)
            self.assertTrue(report["blocked"])
            path = self.base / "history.json"
            old = path.read_bytes()
            legacy.unlink()
            monitor.poll(self.router, {AI}, legacy, manual=True)
            self.assertEqual(path.read_bytes(),old)
            fn.assert_not_called()

    def test_cidr_explained(self):
        self.router.groups[VPN]["include"].append({"address":"8.47.0.0/16"})
        s = dict(self.sample(AI),optional=[])
        row = monitor.diagnose(s,self.router.groups,{})[0]
        self.assertIn("VPN",row["reasons"][0])
        self.assertIn("8.47.0.0/16",row["reasons"][0])

    def test_error_redaction(self):
        with patch.object(r.probe,"probe",side_effect=ValueError("SENSITIVE")):
            res=monitor.poll(self.router,{AI}, self.base/"old.yaml")
            self.assertEqual(res["status"],"alert")
            self.assertNotIn("SENSITIVE",json.dumps(res))

    def test_wrong_tunnel_address(self):
        original=self.router.read
        def read(path):
            result=original(path)
            if path=="show/interface":
                result["Wireguard2"]["address"]="10.30.30.30"
            return result
        self.router.read=read
        with self.assertRaises(r.Conflict):
            self.once(AI)
        self.assertFalse(self.router.edits)

    def test_full_poll_refresh_and_recovery(self):
        missing = self.base / "old.yaml"
        def fake_probe(router, expected):
            return dict(dns={h: [IP] if h == "chatgpt.com" else
                             ["8.8.8.8" if expected[h]=="LV" else "8.8.4.4"] for h in expected},
                        routes={IP: "other","8.8.8.8":"LV","8.8.4.4":"SG"}, voice=[], down=[])
        with patch.object(r.probe, "probe", side_effect=fake_probe), patch.object(
                r.time, "time", side_effect=[1000, 1800, 1900]), patch.object(
                r.probe, "measure", side_effect=[({IP:"other"},[]),({IP:"SG"},[])]):
            first = monitor.poll(self.router,{AI},missing)
            self.assertEqual(self.router.edits,[(AI,False)])
            manual = monitor.poll(self.router,{AI},missing,manual=True)
            self.assertEqual(self.router.edits,[(AI,False)])
            self.assertEqual(manual["history"],first["history"])
            last = monitor.poll(self.router,{AI},missing)
        self.assertEqual(self.router.edits,[(AI,False)])
        self.assertEqual(last["owned"][IP]["host"],"chatgpt.com")
        self.assertEqual(len(last["history"]),2)
        self.assertEqual(first["counts"],{"SG":2,"LV":1})

    def test_missing_dns_prevents_writes(self):
        def partial(router,expected):
            return dict(dns={h:[] for h in expected}, routes={},voice=[],down=[])
        with patch.object(r.probe,"probe",side_effect=partial),patch.object(r,"maintain") as write:
            report=monitor.poll(self.router,{AI},self.base/"absent")
            self.assertIn("DNS",report["warnings"][0])
            write.assert_not_called()

    def test_dns_pressure_and_retry(self):
        import asyncio
        from types import SimpleNamespace
        stats=dict(active=0,high=0,requests=0)
        class Resolver:
            def __init__(self,**kw):
                pass
            async def query(self,name,kind):
                stats["active"]+=1
                stats["high"]=max(stats["high"],stats["active"])
                await asyncio.sleep(0)
                stats["active"]-=1
                stats["requests"]+=1
                return [] if stats["requests"]<=7 else [SimpleNamespace(host="8.8.8.8")]
        original_sleep=asyncio.sleep
        delays=[]
        async def pause(delay):
            if delay: delays.append(delay)
            await original_sleep(0)
        with patch.dict(sys.modules,aiodns=SimpleNamespace(DNSResolver=Resolver)),patch.object(asyncio,"sleep",pause):
            answers=r.probe.lookups([str(n)+".example" for n in range(81)])
        self.assertEqual(delays,[0.5]*22)
        self.assertTrue(all(answers.values()))
        self.assertEqual(stats["requests"],88)
        self.assertLessEqual(stats["high"],4)

    def test_conflicting_ip_with_unprobed_live_domain(self):
        old=self.router.read
        def read(path):
            if path=="show/object-group/fqdn":
                return {"policy":[{"policy-name":"default","group":[
                    {"group-name":VPN,"entry":[{"ipv4":[{"address":IP}]}]}]}]}
            return old(path)
        self.router.read=read
        self.assertIn("Конфликт",self.once(AI)[0])
        self.assertFalse(self.router.edits)

    def test_rotating_dns_confirms_only_current_address(self):
        old = self.sample(VPN)
        old["dns"]["github.com"] = ["8.8.4.4"]
        old["routes"] = {"8.8.4.4":"other"}
        state = {"at":1000}
        state["dns"]=old["dns"]
        current = self.sample(VPN)
        with patch.object(r,"confirm") as check, patch.object(
                r.probe,"measure",side_effect=[({IP:"other"},[]),({IP:"LV"},[])]):
            r.maintain(self.router,current,state,{},1900,[],[],{VPN})
        check.assert_called_once_with("github.com",IP)
        self.assertEqual(self.router.edits,[(VPN,False)])

    def overlap(self):
        s=self.sample(AI)
        s["dns"]["github.com"]=[IP]
        s["routes"][IP]="LV"
        s["optional"]=[]
        r.priority.resolve(s,self.router.groups,r.LABELS,{}, {})
        key,=s["cases"]
        return s,key

    def test_default_conflict_blocks_until_explicit_selection(self):
        s,key=self.overlap()
        first={"at":1000}
        r.maintain(self.router,s,{},first,1000,[],[],set(HOSTS))
        self.assertFalse(self.router.edits)
        r.priority.resolve(s,self.router.groups,r.LABELS,{key:VPN},{})
        self.assertFalse(r.candidates(s))
        self.assertFalse([row for row in monitor.diagnose(s,self.router.groups,{})
                          if row["hits"] and row["status"]!="ok"])
        r.priority.resolve(s,self.router.groups,r.LABELS,{key:AI},{})
        second={"at":1900}
        self.assertFalse(self.router.edits)
        with patch.object(r.probe,"lookups",return_value={"github.com":[IP],"chatgpt.com":[IP]}), patch.object(
                r.probe,"measure",side_effect=[({IP:"LV"},[]),({IP:"SG"},[])]):
            r.maintain(self.router,s,second,{},2800,[],[],set(HOSTS))
        self.assertEqual(self.router.edits,[(AI,False)])
        r.priority.resolve(s,self.router.groups,r.LABELS,{},json.loads(r.LEDGER.read_text()))
        r.maintain(self.router,s,{}, {},3700,[],[],set(HOSTS))
        self.assertEqual(self.router.edits[-1],(AI,True))

    def test_network_scoped_and_no_manual_edits(self):
        s=self.sample(AI)
        self.router.groups[VPN]["include"].append({"address":"8.47.0.0/16"})
        r.priority.resolve(s,self.router.groups,r.LABELS,{}, {})
        key,=s["cases"]
        r.priority.resolve(s,self.router.groups,r.LABELS,{key:AI},{})
        r.check_ip(self.router,s,self.router.groups,self.router.rules,IP,AI,"chatgpt.com")
        self.router.groups[VPN]["include"].append({"address":IP})
        with self.assertRaises(r.Conflict):
            r.check_ip(self.router,s,self.router.groups,self.router.rules,IP,AI,"chatgpt.com")
        self.assertFalse(self.router.edits)

    def test_new_collision_needs_new_choice(self):
        s,key=self.overlap()
        s["dns"]["discord.com"]=[IP]
        r.priority.resolve(s,self.router.groups,r.LABELS,{key:AI},{})
        self.assertIsNone(s["policies"][IP]["winner"])

    def test_priority_follows_domain_not_ip(self):
        s,key=self.overlap()
        new="8.8.8.8"
        s["dns"]={"chatgpt.com":[new],"github.com":[new]}
        r.priority.resolve(s,self.router.groups,r.LABELS,{key:VPN},{})
        self.assertEqual(s["policies"][new]["winner"],VPN)
        self.assertNotIn(IP,s["policies"])

    def test_cached_overlap_during_rotation_and_expiry(self):
        s,key=self.overlap()
        s["dns"]["github.com"]=["8.8.4.4"]
        s["routes"]["8.8.4.4"]="LV"
        cache={"policy":[{"policy-name":"default","group":[{"group-name":VPN,
            "entry":[{"fqdn-ace":"github.com","ipv4":[{"address":IP,"ttl":300}]}]}]}]}
        original=self.router.read
        self.router.read=lambda path: cache if path=="show/object-group/fqdn" else original(path)
        peers=r.priority.cached_peers(self.router,s)
        r.priority.resolve(s,self.router.groups,r.LABELS,{key:AI},{},peers)
        self.assertEqual(s["policies"][IP]["winner"],AI)
        self.assertNotIn("8.8.4.4",s["policies"])
        r.check_ip(self.router,s,self.router.groups,self.router.rules,IP,AI,"chatgpt.com")
        cache["policy"][0]["group"][0]["entry"][0]["ipv4"][0]["ttl"]=0
        with self.assertRaises(r.Conflict):
            r.check_ip(self.router,s,self.router.groups,self.router.rules,IP,AI,"chatgpt.com")
        self.assertFalse(r.priority.cached_peers(self.router,s))

    def split_pair(self, live=False, age=800):
        sample,key=self.overlap()
        sample["active"]=self.router.rules
        if not live:
            sample["dns"]["github.com"]=["8.8.4.4"]
            sample["routes"]["8.8.4.4"]="LV"
        binding={"address":IP,"ttl":300,"last-updated":age}
        cache={"policy":[{"policy-name":"default","group":[{"group-name":VPN,
            "entry":[{"fqdn-ace":"github.com","type":"config","ipv4":[binding]}]}]}]}
        old_read=self.router.read
        self.router.read=lambda path:cache if path=="show/object-group/fqdn" else old_read(path)
        r.priority.resolve(sample,self.router.groups,r.LABELS,{key:r.priority.SEPARATE},{},
                           r.priority.cached_peers(self.router,sample))
        self.assertEqual(r.priority.want(sample,"chatgpt.com",IP),"SG")
        self.assertEqual(r.priority.want(sample,"github.com",IP),"LV")
        return sample

    def run_split(self, sample, enabled=None, success=True):
        first,second={"at":1000},{"at":1900}
        actions,warnings=[],[]
        active=enabled if enabled is not None else set(HOSTS)
        first = {}
        routes={IP:"SG" if success else "LV","8.8.4.4":"LV"}
        with patch.object(r.probe,"lookups",side_effect=lambda hosts:{h:sample["dns"][h] for h in hosts}), patch.object(
                r.probe,"measure",side_effect=[({IP:"LV"},[]),(routes,[])]):
            r.maintain(self.router,sample,first,second,1900,actions,warnings,active)
        return actions,warnings

    def test_stale_cache_split_is_verified_without_ip_edits(self):
        sample=self.split_pair()
        before=copy.deepcopy(self.router.groups)
        actions,warnings=self.run_split(sample)
        self.assertEqual(self.router.edits,[(VPN,True),(VPN,False)])
        self.assertEqual(self.router.groups,before)
        self.assertFalse(r.PENDING.exists())
        self.assertFalse(r.LEDGER.exists())
        self.assertFalse(warnings)
        self.assertIn("Проверено",actions[-1])
        self.assertEqual(sample["routes"],{IP:"SG","8.8.4.4":"LV"})

    def test_do_not_refresh_genuinely_shared_ip(self):
        self.run_split(self.split_pair(live=True))
        self.assertFalse(self.router.edits)

    def multi(self, extra=1, choose=True, cached=False):
        sample=self.split_pair()
        other=[f"ai{i}.example" for i in range(extra)]
        for h in other:
            self.router.groups[AI]["include"].append({"address":h})
            sample["dns"][h]=["1.1.1.1"] if cached else [IP]
            if cached:
                sample["routes"]["1.1.1.1"]="SG"
        sample["expected"],sample["owners"],_,_=r.targets(self.router.groups,self.router.rules)
        peers={IP:{"github.com",*other}}
        choices={next(iter(sample["cases"])):r.priority.SEPARATE}
        if choose:
            choices.update({f"dns|a|{h}|v|github.com":r.priority.SEPARATE for h in other})
        r.priority.resolve(sample,self.router.groups,r.LABELS,choices,{},peers)
        return sample

    def test_three_domains_with_cached_same_exit_peer(self):
        sample=self.multi(cached=True)
        with patch.object(r.probe,"lookups",side_effect=lambda names:{h:sample["dns"][h] for h in names}), patch.object(
                r.probe,"measure",side_effect=[({IP:"LV"},[]),({IP:"SG","8.8.4.4":"LV","1.1.1.1":"SG"},[])]):
            actions,warnings=[],[]
            r.maintain(self.router,sample,{}, {},1000,actions,warnings,set(HOSTS))
        self.assertFalse(warnings)
        self.assertIn("ai0.example",actions[-1])
        self.assertEqual(self.router.edits,[(VPN,True),(VPN,False)])

    def test_many_current_hosts_same_exit(self):
        actions,warnings=self.run_split(self.multi(4))
        self.assertFalse(warnings)
        self.assertIn("ai3.example",actions[-1])
        self.assertEqual(self.router.edits,[(VPN,True),(VPN,False)])

    def test_multi_requires_all_consents(self):
        self.run_split(self.multi(2,choose=False))
        self.assertFalse(self.router.edits)

    def test_multi_live_shared_ip_blocks(self):
        sample=self.multi()
        sample["dns"]["github.com"].append(IP)
        self.run_split(sample)
        self.assertFalse(self.router.edits)

    def test_multi_missing_answer_blocks(self):
        sample=self.multi()
        del sample["dns"]["ai0.example"]
        self.run_split(sample)
        self.assertFalse(self.router.edits)

    def test_fast_batch_includes_transitive_peers(self):
        report=self.quick_fixture()
        report["rows"].append(dict(host="ai0.example",hits=[],status="ok"))
        choices={"dns|a|chatgpt.com|v|github.com":r.priority.SEPARATE,
                 "dns|a|ai0.example|v|github.com":r.priority.SEPARATE}
        self.assertEqual(watch.Watch().select(self.router,report,choices,0),
                         {"chatgpt.com","ai0.example","github.com"})

    def test_do_not_refresh_fresh_cache(self):
        self.run_split(self.split_pair(age=28))
        self.assertFalse(self.router.edits)

    def test_require_both_lists_enabled(self):
        self.run_split(self.split_pair(),{AI})
        self.assertFalse(self.router.edits)

    def test_failed_verify_warns(self):
        actions,warnings=self.run_split(self.split_pair(),success=False)
        self.assertTrue(warnings)
        self.assertFalse(any("Проверено" in a for a in actions))

    def test_restore_after_lost_response(self):
        sample=self.split_pair()
        before=copy.deepcopy(self.router.groups)
        original=self.router.post
        def fail_once(*args):
            response=original(*args)
            if len(self.router.edits)==1:
                raise TimeoutError()
            return response
        self.router.post=fail_once
        with self.assertRaises(TimeoutError):
            self.run_split(sample)
        self.assertEqual(self.router.groups,before)
        self.assertFalse(r.PENDING.exists())

    def test_restore_even_if_cache_poll_fails(self):
        sample=self.split_pair()
        before=copy.deepcopy(self.router.groups)
        with patch.object(r,"_wait_detached",side_effect=TimeoutError()), self.assertRaises(TimeoutError):
            self.run_split(sample)
        self.assertEqual(self.router.groups,before)
        self.assertFalse(r.PENDING.exists())

    def explicit(self, sample, key=None, enabled=None):
        chosen = key or next(iter(sample["cases"]))
        def snap(router, expected):
            return dict(dns={**sample["dns"], "discord.com":["1.1.1.1"]},
                        routes={**sample["routes"],"1.1.1.1":"LV"}, voice=[], down=[])
        with patch.object(r.probe,"probe",side_effect=snap), patch.object(
                r.probe,"lookups",side_effect=lambda hosts:{h:sample["dns"][h] for h in hosts}), patch.object(
                r.probe,"measure",side_effect=[({IP:"LV"},[]),({IP:"SG","8.8.4.4":"LV"},[])]), patch.object(
                r,"maintain",side_effect=AssertionError("unrelated edits")):
            return monitor.poll(self.router,enabled if enabled is not None else set(HOSTS),
                                self.base/"unused",True,{chosen:r.priority.SEPARATE},chosen)

    def test_button_refreshes_only_stale_pair_immediately(self):
        s=self.split_pair()
        before=copy.deepcopy(self.router.groups)
        report=self.explicit(s)
        self.assertEqual(self.router.edits,[(VPN,True),(VPN,False)])
        self.assertEqual(before,self.router.groups)
        self.assertIn("Проверено", report["actions"][-1])
        self.assertFalse(report["warnings"])
        hist=json.loads((self.base/"history.json").read_text(encoding="utf-8"))
        self.assertNotIn("at",hist)
        self.assertNotIn("split_seen",hist)
        self.assertTrue(hist["history"][-1]["manual"])
        again=self.explicit(s)
        self.assertIn("отложено",again["warnings"][0])
        self.assertEqual(len(self.router.edits),2)

    def test_button_does_not_touch_shared_live_ip(self):
        report=self.explicit(self.split_pair(live=True))
        self.assertIn("AdGuard",report["warnings"][0])
        self.assertFalse(self.router.edits)

    def test_button_never_edits_a_different_pair(self):
        self.explicit(self.split_pair(),key="dns|a|chatgpt.com|d|discord.com")
        self.assertFalse(self.router.edits)

    def test_button_observes_ttl_auto_and_pending(self):
        self.explicit(self.split_pair(age=10))
        self.explicit(self.split_pair(),enabled={AI})
        r.PENDING.write_text("{}")
        self.explicit(self.split_pair())
        self.assertFalse(self.router.edits)
        self.assertTrue(r.PENDING.exists())

    def test_dynamic_peer_shows_only_configured_parent(self):
        old_read=self.router.read
        cache={"policy":[{"policy-name":"default","group":[{"group-name":VPN,
            "entry":[{"parent":"github.com.","fqdn":"private.github.com.","ipv4":[{"address":IP,"ttl":30}]}]}]}]}
        self.router.read=lambda path:cache if path=="show/object-group/fqdn" else old_read(path)
        sample=self.sample(AI)
        sample["optional"]=[]
        self.assertFalse(r.priority.cached_peers(self.router,sample))
        rows=monitor.diagnose(sample,self.router.groups,{})
        self.assertIn("поддомен github.com",str(rows))
        self.assertNotIn("private.",str(rows))

    def quick_fixture(self):
        sample=self.sample(AI)
        sample.update(dns={"chatgpt.com":[IP],"github.com":["1.1.1.1"],"discord.com":["8.8.4.4"]},
                      routes={IP:"SG","1.1.1.1":"LV","8.8.4.4":"LV"},optional=[])
        self.router.sign_ins=0
        self.nat=[{"dst":IP,"dst-out":DATA["tunnels"]["LV"],"protocol":"TCP","dport":443}]
        read=self.router.read
        self.router.read=lambda path:self.nat if path=="show/ip/nat" else read(path)
        return dict(rows=monitor.diagnose(sample,self.router.groups,{}),cases={},via=sample["via"],
                    warnings=[],status="ok",counts={"LV":2,"SG":1},at="full",ready=True,history=[])

    def test_new_live_flow_repairs_first_time_without_altering_full_history(self):
        report=self.quick_fixture()
        path=self.base/"history.json"
        path.write_text(json.dumps(dict(at=1000,dns={"github.com":["1.1.1.1"]},history=[])))
        live=watch.Watch()
        with patch.object(r.probe,"probe",return_value=dict(dns={"chatgpt.com":[IP]},
                routes={IP:"LV"},down=[],voice=[])) as active,patch.object(
                r.probe,"measure",side_effect=[({IP:"LV"},[]),({IP:"SG"},[])]):
            result=live.run(self.router,report,{AI},self.base/"absent",{})
        self.assertEqual(self.router.edits,[(AI,False)])
        self.assertEqual(set(active.call_args.args[1]),{"chatgpt.com"})
        self.assertEqual(result["at"],"full")
        self.assertEqual(len(result["rows"]),len(report["rows"]))
        self.assertEqual(result["counts"],{"LV":2,"SG":1})
        state=json.loads(path.read_text(encoding="utf-8"))
        self.assertTrue(state["history"][-1]["fast"])
        self.assertEqual(state["dns"],{"github.com":["1.1.1.1"]})
        self.assertEqual(state["at"],1000)

    def test_passive_udp_alone_cannot_write(self):
        report=self.quick_fixture()
        self.nat[0]["protocol"]="UDP"
        with patch.object(r.probe,"probe",return_value=dict(dns={"chatgpt.com":[IP]},
                routes={IP:"SG"},down=[],voice=[])):
            result=watch.Watch().run(self.router,report,{AI},self.base/"absent",{})
        self.assertEqual(result["watch"]["checks"],1)
        self.assertFalse(self.router.edits)
        self.assertFalse((self.base/"history.json").exists())

    def test_fast_selection_and_repeat_throttle(self):
        report=self.quick_fixture()
        live=watch.Watch()
        choice={"dns|a|chatgpt.com|v|github.com":r.priority.SEPARATE}
        self.assertEqual(live.select(self.router,report,choice,0),{"chatgpt.com","github.com"})
        self.assertFalse(live.select(self.router,report,choice,10))
        self.assertEqual(live.select(self.router,report,choice,61),{"chatgpt.com","github.com"})
        self.nat[0]["dst-out"]=DATA["tunnels"]["SG"]
        self.assertFalse(live.select(self.router,report,choice,121))
        self.nat[0].update(dport=80,**{"dst-out":"other"})
        self.assertFalse(live.select(self.router,report,choice,182))

    def test_fresh_cdn_destination_in_router_cache(self):
        report=self.quick_fixture()
        self.nat[0]["dst"]="1.0.0.1"
        read=self.router.read
        cache={"policy":[{"policy-name":"default","group":[{"group-name":AI,"entry":[
            {"fqdn-ace":"chatgpt.com","ipv4":[{"address":"1.0.0.1","ttl":60}]}]}]}]}
        self.router.read=lambda path:cache if path=="show/object-group/fqdn" else read(path)
        self.assertEqual(watch.Watch().select(self.router,report,{},0),{"chatgpt.com"})

    def test_fast_does_not_withdraw_unrelated_owned_entry(self):
        report=self.quick_fixture()
        owned={"8.8.8.8":{"group":VPN,"host":"github.com","last":0,"policy":["old"]}}
        self.router.groups[VPN]["include"].append({"address":"8.8.8.8"})
        r.LEDGER.write_text(json.dumps(owned))
        with patch.object(r.probe,"probe",return_value=dict(dns={"chatgpt.com":[IP]},
                routes={IP:"SG"},down=[],voice=[])):
            watch.Watch().run(self.router,report,{AI,VPN},self.base/"absent",{})
        self.assertFalse(self.router.edits)
        self.assertEqual(json.loads(r.LEDGER.read_text()),owned)

    def test_fast_guard_checks_peer_outside_scope(self):
        report=self.quick_fixture()
        with patch.object(r.probe,"probe",return_value=dict(dns={"chatgpt.com":["1.1.1.1"]},
                routes={"1.1.1.1":"LV"},down=[],voice=[])):
            result=watch.Watch().run(self.router,report,{AI},self.base/"absent",{})
        self.assertFalse(self.router.edits)
        self.assertEqual(result["rows"][0]["status"],"conflict")
