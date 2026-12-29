import tempfile,pathlib,unittest,threading,urllib.request,urllib.error,json,os
from miora.core import Library,Invalid
from miora.epic_local import parse_manifest,scan_manifest_directory
from miora.server import create_server

def item(app="Game_123",name="Синтетическая игра Epic",**extra):
    return json.dumps({"AppName":app,"DisplayName":name,**extra},ensure_ascii=False).encode()

class EpicMetadata(unittest.TestCase):
    def test_allowlist_and_conflicts(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td).resolve()
            (p/"a.item").write_bytes(item(InstallLocation="SyntheticPath",LaunchExecutable="synthetic.exe",Account="SYNTHETIC_IGNORED"))
            (p/"b.item").write_bytes(item())
            (p/"c.item").write_bytes(item("Other","First"))
            (p/"d.item").write_bytes(item("Other","Second"))
            (p/"large.item").write_bytes(b"x"*131073)
            (p/"credentials.json").write_bytes(item("NotImported","Do not read"))
            (p/"bad.item").write_bytes(b'{"AppName":"x","AppName":"y","DisplayName":"T"}')
            try:(p/"link.item").symlink_to(p/"credentials.json")
            except OSError:pass
            before={x.name:x.read_bytes() for x in p.iterdir()}
            result=scan_manifest_directory(str(p));self.assertEqual(len(result["games"]),1)
            self.assertEqual(result["games"][0],{"appid":"Game_123","title":"Синтетическая игра Epic","license":"unknown","launchable":False})
            self.assertGreaterEqual(result["skipped"],5)
            self.assertEqual(before,{x.name:x.read_bytes() for x in p.iterdir()})
    def test_invalid_app_or_json(self):
        for raw in [item("../path"),item("x",""),b'{"appname":"x","DisplayName":"T"}',b'{"AppName":"x","appname":"y","DisplayName":"T"}',b'{"AppName":"x","DisplayName":"T","a":NaN}',b'[]',b'{"AppName":"x","DisplayName":"T","n":'+b'['*13+b'0'+b']'*13+b'}']:
            with self.assertRaises(Invalid):parse_manifest(raw,"fixture")
    def test_provider_dedupe_distinct_and_preserve(self):
        with tempfile.TemporaryDirectory() as td:
            lib=Library(pathlib.Path(td)/"library.db")
            lib.import_steam([{"appid":"123","title":"Steam"}])
            row=parse_manifest(item("123"),"fixture")
            self.assertEqual(lib.import_epic([row]),{"added":1,"duplicates":0})
            epic=next(g for g in lib.list() if g["source"]=="epic")
            self.assertFalse(epic["launchable"]);self.assertIsNone(epic["exe"])
            lib.edit(epic["id"],"Edited",True);self.assertEqual(lib.import_epic([row]),{"added":0,"duplicates":1})
            games=lib.list();self.assertEqual(len(games),2)
            self.assertTrue(any(g["source"]=="epic" and g["title"]=="Edited" and g["favorite"] for g in games))
            self.assertTrue(any(g["source"]=="steam" for g in games))

class EpicHTTP(unittest.TestCase):
    def test_selected_consent_cross_source_replay_and_no_paths(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td).resolve();epic=p/"Manifests";epic.mkdir();steam=p/"steamapps";steam.mkdir()
            (epic/"one.item").write_bytes(item());(epic/"two.item").write_bytes(item("Other","Другая игра"))
            (steam/"appmanifest_123.acf").write_bytes(b'"AppState" {"appid" "123" "name" "Steam fixture"}')
            server,token=create_server(p/"library.db",steam_directory_picker=lambda:str(steam),epic_directory_picker=lambda:str(epic))
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start();base=f"http://127.0.0.1:{server.server_port}"
            def call(path,data=None,auth=True,origin=base):
                h={"X-Miora-Session":token} if auth else {}
                if data is not None:h.update({"Content-Type":"application/json","Origin":origin})
                req=urllib.request.Request(base+path,None if data is None else json.dumps(data).encode(),h)
                with urllib.request.urlopen(req,timeout=5) as r:return json.loads(r.read())
            try:
                for kwargs in [{"auth":False},{"origin":"https://example.invalid"}]:
                    with self.assertRaises(urllib.error.HTTPError):call("/api/epic/choose",{},**kwargs)
                with self.assertRaises(urllib.error.HTTPError):call("/api/epic/choose",{"path":str(epic)})
                e=call("/api/epic/choose",{});s=call("/api/steam/choose",{})
                self.assertEqual(len(e["games"]),2);self.assertEqual(call("/api/state")["games"],[])
                with self.assertRaises(urllib.error.HTTPError):call("/api/epic/confirm",{"preview":s["preview"],"appids":["123"]})
                with self.assertRaises(urllib.error.HTTPError):call("/api/steam/confirm",{"preview":e["preview"],"appids":["Game_123"]})
                self.assertEqual(call("/api/epic/confirm",{"preview":e["preview"],"appids":["Game_123"]}),{"added":1,"duplicates":0})
                self.assertEqual(call("/api/steam/confirm",{"preview":s["preview"],"appids":["123"]}),{"added":1,"duplicates":0})
                with self.assertRaises(urllib.error.HTTPError):call("/api/epic/confirm",{"preview":e["preview"],"appids":["Other"]})
                newer=call("/api/epic/choose",{})
                self.assertEqual(call("/api/epic/confirm",{"preview":newer["preview"],"appids":["Game_123"]}),{"added":0,"duplicates":1})
                newer=call("/api/epic/choose",{})
                with self.assertRaises(urllib.error.HTTPError):call("/api/epic/confirm",{"preview":newer["preview"],"appids":["MadeUp"]})
                games=call("/api/state")["games"];self.assertEqual(len(games),2);self.assertTrue(all(not g["launchable"] for g in games))
            finally:server.shutdown();server.server_close();worker.join()
