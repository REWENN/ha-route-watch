import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.route_watch import repair as r, monitor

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

    def _request(self, path, batch):
        assert path == "/rci/"
        if "system" in batch[0]:
            self.dirty = False
        else:
            fqdn = batch[0]["object-group"]["fqdn"]
            group, = fqdn
            val, = fqdn[group]["include"]
            assert val["address"] == IP
            self.edits.append((group, val.get("no", False)))
            if val.get("no"):
                self.groups[group]["include"].remove({"address": IP})
            else:
                self.groups[group]["include"].append(val)
            self.dirty = True
        return type("Reply", (), {"status": 200}), b'[{"ok":true}]'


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

    def twice(self, group, success=True, delay=900):
        sample = self.sample(group)
        first = {"at": 1000}
        r.maintain(self.router, sample, {}, first, 1000, [], [], set(HOSTS))
        self.assertFalse(self.router.edits)
        target = sample["via"][group] if success else "other"
        with patch.object(r.probe, "measure", side_effect=[({IP: "other"}, []), ({IP: target}, [])]):
            warnings = []
            r.maintain(self.router, sample, first, {}, 1000 + delay, [], warnings, set(HOSTS))
            return warnings

    def test_neural_networks(self):
        self.twice(AI)
        self.assertEqual(self.router.edits, [(AI, False)])
        self.assertEqual(json.loads(r.LEDGER.read_text())[IP]["group"], AI)
        self.assertFalse(r.PENDING.exists())

    def test_discord(self):
        self.twice(DISCORD)
        self.assertEqual(self.router.edits, [(DISCORD, False)])

    def test_vpn_respects_selected_interface(self):
        self.router.rules[-1]["interface"] = "Wireguard2"
        self.assertEqual(self.sample(VPN)["via"][VPN], "SG")
        self.twice(VPN)
        self.assertEqual(self.router.edits, [(VPN, False)])

    def test_rollback_on_wrong_exit(self):
        original = copy.deepcopy(self.router.groups)
        with self.assertRaises(r.Conflict):
            self.twice(AI, False)
        self.assertEqual(self.router.groups, original)
        self.assertFalse(r.PENDING.exists())

    def test_manual_range(self):
        self.router.groups[VPN]["include"].append({"address": "8.47.69.0/24"})
        self.assertIn("8.47.69.0/24", self.twice(AI)[0])
        self.assertFalse(self.router.edits)

    def test_cannot_delete_manual(self):
        self.router.groups[VPN]["include"].append({"address": IP})
        with self.assertRaises(r.Conflict):
            r.change_one(self.router, {}, VPN, IP, 10)
        self.assertFalse(self.router.edits)

    def test_no_rapid_or_stale_confirmation(self):
        self.twice(AI, delay=10)
        self.twice(AI, delay=3000)
        self.assertFalse(self.router.edits)

    def test_no_commit_of_manual_edits(self):
        self.router.dirty = True
        with self.assertRaises(r.Conflict):
            self.twice(VPN)
        self.assertFalse(self.router.edits)

    def test_expiry_own_ip_only(self):
        self.twice(DISCORD)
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
        r.maintain(self.router,s,first,{},1900,[],[],{VPN})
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
            self.twice(AI)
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
            manual = monitor.poll(self.router,{AI},missing,manual=True)
            self.assertFalse(self.router.edits)
            self.assertEqual(manual["history"],first["history"])
            last = monitor.poll(self.router,{AI},missing)
        self.assertEqual(self.router.edits,[(AI,False)])
        self.assertEqual(last["owned"][IP]["host"],"chatgpt.com")
        self.assertEqual(len(last["history"]),2)
        self.assertEqual(last["counts"],{"SG":2,"LV":1})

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
        with patch.dict(sys.modules,aiodns=SimpleNamespace(DNSResolver=Resolver)):
            answers=r.probe.lookups([str(n)+".example" for n in range(81)])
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
        self.assertIn("Конфликт",self.twice(AI)[0])
        self.assertFalse(self.router.edits)

    def test_rotating_dns_confirms_only_current_address(self):
        old = self.sample(VPN)
        old["dns"]["github.com"] = ["8.8.4.4"]
        old["routes"] = {"8.8.4.4":"other"}
        state = {"at":1000}
        r.maintain(self.router,old,{},state,1000,[],[],{VPN})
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
        self.assertFalse(first["evidence"])
        r.priority.resolve(s,self.router.groups,r.LABELS,{key:VPN},{})
        self.assertFalse(r.candidates(s))
        self.assertFalse([row for row in monitor.diagnose(s,self.router.groups,{})
                          if row["hits"] and row["status"]!="ok"])
        r.priority.resolve(s,self.router.groups,r.LABELS,{key:AI},{})
        second={"at":1900}
        r.maintain(self.router,s,first,second,1900,[],[],set(HOSTS))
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
