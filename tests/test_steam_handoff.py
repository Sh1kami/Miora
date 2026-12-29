import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from miora.core import Invalid, Library
from miora.server import create_server
from miora.steam_handoff import launch_uri, registered_handler, build_argv, SteamHandoff

class HandoffTests(unittest.TestCase):
    def test_typed_and_registry(self):
        self.assertEqual(launch_uri("570"),"steam://run/570")
        for x in ("0","0570","570/args","570?x=1","570 --foo","4294967296",570,"５７０"):
            with self.assertRaises(Invalid):launch_uri(x)
        self.assertEqual(registered_handler('"C:\\Steam\\steam.exe" -- "%1"'),("C:\\Steam\\steam.exe",True))
        for cmd in ("steam.exe %1",'"a.exe" "%1" -extra','"a.exe" "%1" & cmd','"a.exe" "%2"','"a.exe" -- "%1" --x'):
            with self.assertRaises(Invalid):registered_handler(cmd)
        self.assertEqual(build_argv("steam.exe",True,"run","570"),["steam.exe","--","steam://run/570"])
        self.assertEqual(build_argv("steam.exe",False,"tray"),["steam.exe","-silent"])
        with self.assertRaises(Invalid):build_argv("steam.exe",True,"run","570/anything")
    def test_signature_registration_and_fixed_spawn(self):
        with tempfile.TemporaryDirectory() as td:
            canonical=Path(td).resolve(strict=True)
            exe=canonical/"steam.exe";exe.write_bytes(b"synthetic")
            other=canonical/"other.exe";other.write_bytes(b"synthetic")
            events=[]
            def fake_spawn(argv,**kw):events.append((argv,kw))
            def make(path=exe, signed=True):
                return SteamHandoff(registration=lambda:(str(exe),f'"{path}" -- "%1"'),signature=lambda _:signed,spawn=fake_spawn,platform="nt")
            for adapter in (make(other),make(signed=False)):
                with self.assertRaises(Invalid):adapter.transfer("run","570")
            self.assertEqual(events,[])
            result=make().transfer("run","570")
            self.assertFalse(result["gameLaunchVerified"]);self.assertFalse(result["accountVerified"])
            self.assertEqual(events[0],([str(exe),"--","steam://run/570"],{"cwd":str(canonical),"shell":False}))
            make().transfer("tray")
            self.assertEqual(events[1][0],[str(exe),"-silent"])
            def altering(path):
                path.write_bytes(b"changed during check");return True
            adapter=SteamHandoff(registration=lambda:(str(exe),f'"{exe}" "%1"'),signature=altering,spawn=fake_spawn,platform="nt")
            with self.assertRaises(Invalid):adapter.transfer("open")
            self.assertEqual(len(events),2)
    def test_real_http_opt_in_scope_and_disabled(self):
        with tempfile.TemporaryDirectory() as td:
            db=Path(td)/"library.db";l=Library(db);l.import_steam([{"appid":"570","title":"Dota fixture"}]);l.import_epic([{"appid":"EpicFixture","title":"Epic fixture"}]);ids={r["source"]:r["id"] for r in l.list()}
            events=[]
            class Fixture:
                def transfer(self,action,appid):events.append((action,appid));return {"handoff":"requested","gameLaunchVerified":False,"accountVerified":False}
            server,token=create_server(db,steam_handoff=Fixture());thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def call(path,data=None,auth=True,origin=True):
                headers={"Origin":base if origin else "https://bad.invalid","Content-Type":"application/json"}
                if auth:headers["X-Miora-Session"]=token
                req=urllib.request.Request(base+path,None if data is None else json.dumps(data).encode(),headers)
                with urllib.request.urlopen(req,timeout=5) as r:return json.load(r)
            try:
                state=call("/api/state");self.assertFalse(state["steamHandoffEnabled"])
                self.assertTrue(all(p["account"]=="not_connected" for p in state["providers"]))
                with self.assertRaises(urllib.error.HTTPError):call("/api/steam/client",{"action":"run","id":ids["steam"]})
                call("/api/setting",{"key":"steamHandoff","value":"yes"})
                for data in ({"action":"run","id":ids["epic"]},{"action":"run","appid":"570"},{"action":"tray","id":ids["steam"]},{"action":"install"},{"action":"open","path":"unknown"}):
                    with self.assertRaises(urllib.error.HTTPError):call("/api/steam/client",data)
                for auth,origin in ((False,True),(True,False)):
                    with self.assertRaises(urllib.error.HTTPError):call("/api/steam/client",{"action":"open"},auth,origin)
                self.assertEqual(events,[])
                self.assertFalse(call("/api/steam/client",{"action":"run","id":ids["steam"]})["gameLaunchVerified"])
                call("/api/steam/client",{"action":"tray"})
                self.assertEqual(events,[("run","570"),("tray",None)])
                call("/api/setting",{"key":"steamHandoff","value":"no"})
                with self.assertRaises(urllib.error.HTTPError):call("/api/steam/client",{"action":"open"})
                self.assertEqual(len(events),2)
            finally:server.shutdown();server.server_close();thread.join()
