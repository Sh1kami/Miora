import tempfile,pathlib,unittest,sqlite3,threading,urllib.request,urllib.error,json,os
from contextlib import closing
from unittest.mock import patch
from miora.core import Library,Invalid
from miora.steam_local import scan_manifest_directory,parse_manifest
from miora.server import create_server
def acf(appid="123",name="Синтетическая игра"):
    return ('"AppState"\n{\n"appid" "'+appid+'"\n"name" "'+name+'"\n"StateFlags" "4"\n"UserConfig" { "language" "russian" }\n}').encode()
class SteamMetadata(unittest.TestCase):
    def test_read_only_bounded_preview(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td).resolve()
            (p/"appmanifest_123.acf").write_bytes(acf())
            (p/"appmanifest_234.acf").write_bytes(acf("999"))
            (p/"appmanifest_345.acf").write_bytes(b"x"*131073)
            (p/"loginusers.vdf").write_bytes(b"private fixture not to read")
            if hasattr(os,"symlink"):
                try:(p/"appmanifest_444.acf").symlink_to(p/"loginusers.vdf")
                except OSError:pass
            before={x.name:x.read_bytes() for x in p.iterdir()}
            # Exercise the Windows DirEntry metadata limitation without
            # weakening the actual handle identity checks on any platform.
            scandir=os.scandir
            class Entry:
                def __init__(self, entry):
                    self.name=entry.name;self.path=entry.path
                def stat(self, *, follow_symlinks):
                    raise AssertionError("scanner must obtain fresh file identity")
            class Entries:
                def __enter__(self):
                    self.entries=scandir(p);return (Entry(entry) for entry in self.entries)
                def __exit__(self,*args):self.entries.close()
            with patch("miora.manifest_scan.os.scandir",return_value=Entries()):
                got=scan_manifest_directory(str(p))
            self.assertEqual(len(got["games"]),1);self.assertEqual(got["games"][0]["title"],"Синтетическая игра")
            self.assertFalse(got["games"][0]["launchable"]);self.assertEqual(got["games"][0]["license"],"unknown")
            self.assertGreaterEqual(got["skipped"],2)
            self.assertEqual(before,{x.name:x.read_bytes() for x in p.iterdir()})
    def test_reject_malformed_and_duplicate_fields(self):
        for bad in [b'"AppState" {"appid" "123" "name" "x" "NAME" "y"}',b'"AppState" {"appid" "123" "name" "x"',b'"AppState" {"appid" "123" "name" "x"} #include "anything"']:
            with self.assertRaises(Invalid):parse_manifest(bad,"123")
    def test_migrate_and_deduplicate_preserve_edit(self):
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/"library.db"
            with closing(sqlite3.connect(path)) as c, c:
                c.execute("CREATE TABLE games(id TEXT PRIMARY KEY,title TEXT NOT NULL,exe TEXT UNIQUE,favorite INTEGER NOT NULL DEFAULT 0,created TEXT NOT NULL,last_launch TEXT)")
                c.execute("INSERT INTO games(id,title,created) VALUES('existing','Local','now')")
                c.execute("PRAGMA user_version=1")
            lib=Library(path);row=parse_manifest(acf(),"123")
            self.assertEqual(lib.import_steam([row]),{"added":1,"duplicates":0})
            steam=next(g for g in lib.list() if g["source"]=="steam");self.assertIsNone(steam["exe"]);self.assertFalse(steam["launchable"])
            lib.edit(steam["id"],"Amended",True);self.assertEqual(lib.import_steam([row]),{"added":0,"duplicates":1})
            items=Library(path).list();self.assertEqual(len(items),2)
            self.assertTrue(any(g["id"]=="existing" and g["source"]=="local" for g in items));self.assertTrue(any(g["title"]=="Amended" and g["favorite"] for g in items))
class SteamHTTP(unittest.TestCase):
    def test_preview_confirmation_replay_no_arbitrary_path(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td).resolve(); folder=p/"steamapps";folder.mkdir()
            (folder/"appmanifest_123.acf").write_bytes(acf())
            (folder/"appmanifest_456.acf").write_bytes(acf("456","Другая игра"))
            # Native dialog is substituted only by fixture in this process, not via HTTP.
            server,token=create_server(p/"library.db",steam_directory_picker=lambda:str(folder))
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def call(path,data=None,origin=base,auth=True):
                h={"X-Miora-Session":token} if auth else {}
                if data is not None:h.update({"Content-Type":"application/json","Origin":origin})
                req=urllib.request.Request(base+path,None if data is None else json.dumps(data).encode(),h)
                with urllib.request.urlopen(req,timeout=5) as r:return json.loads(r.read())
            try:
                for bad in [{"directory":str(folder)},{"path":str(folder)}]:
                    with self.assertRaises(urllib.error.HTTPError):call("/api/steam/choose",bad)
                with self.assertRaises(urllib.error.HTTPError):call("/api/steam/choose",{},origin="https://example.invalid")
                with self.assertRaises(urllib.error.HTTPError):call("/api/steam/choose",{},auth=False)
                prev=call("/api/steam/choose",{})
                self.assertEqual(len(prev["games"]),2)
                self.assertEqual(call("/api/state")["games"],[])
                with self.assertRaises(urllib.error.HTTPError):call("/api/steam/confirm",{"preview":"fabricated","appids":["123"]})
                k=prev["preview"]
                self.assertEqual(call("/api/steam/confirm",{"preview":k,"appids":["123"]}),{"added":1,"duplicates":0})
                with self.assertRaises(urllib.error.HTTPError):call("/api/steam/confirm",{"preview":k,"appids":["456"]})
                items=call("/api/state")["games"];self.assertEqual(len(items),1);self.assertFalse(items[0]["launchable"])
                prev=call("/api/steam/choose",{})
                self.assertEqual(call("/api/steam/confirm",{"preview":prev["preview"],"appids":["123"]}),{"added":0,"duplicates":1})
                prev=call("/api/steam/choose",{})
                with self.assertRaises(urllib.error.HTTPError):call("/api/steam/confirm",{"preview":prev["preview"],"appids":["999"]})
                self.assertEqual(len(call("/api/state")["games"]),1)
            finally:server.shutdown();server.server_close();worker.join()
