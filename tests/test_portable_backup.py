import tempfile,pathlib,unittest,threading,urllib.request,urllib.error,json
from miora.core import Library,Invalid
from miora.portable_backup import export_library,decode_backup,encode_backup,preview_library,import_library
from miora.server import create_server

class PortableBackup(unittest.TestCase):
    def test_roundtrip_portable_and_preserve(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);exe=p/"synthetic.exe";exe.write_bytes(b"fixture")
            original=Library(p/"original.db");rid=original.add("Local fixture",str(exe))
            original.edit(rid,"Portable name",True)
            original.import_steam([{"appid":"123","title":"Steam fixture"}])
            original.import_epic([{"appid":"123","title":"Epic fixture"}])
            raw=export_library(original)
            self.assertNotIn(str(exe).encode(),raw);self.assertNotIn(b"exe",raw);self.assertNotIn(b"last_launch",raw)
            rows=decode_backup(raw.decode());self.assertEqual(len(rows),3)
            restored=Library(p/"restore.db")
            self.assertEqual(preview_library(restored,rows)["new"],3)
            self.assertEqual(restored.list(),[])
            self.assertEqual(import_library(restored,rows),{"added":3,"duplicates":0})
            games=restored.list();self.assertTrue(all(not g["launchable"] and g["exe"] is None for g in games))
            self.assertEqual({g["source"] for g in games},{"local","steam","epic"})
            same=next(g for g in games if g["source"]=="local");self.assertEqual(same["id"],rid);self.assertTrue(same["favorite"])
            original.edit(rid,"Keep existing name",False)
            self.assertEqual(import_library(original,rows),{"added":0,"duplicates":3})
            same=next(g for g in original.list() if g["id"]==rid)
            self.assertEqual(same["title"],"Keep existing name");self.assertFalse(same["favorite"]);self.assertEqual(same["exe"],str(exe.resolve()))
            self.assertTrue(exe.exists())

    def test_corrupt_unknown_duplicate_oversize(self):
        rows=[{"source":"local","recordId":"1"*32,"title":"Fixture","favorite":False}]
        raw=encode_backup(rows).decode();self.assertEqual(decode_backup(raw),rows)
        tampered=json.loads(raw);tampered["records"][0]["title"]="Changed"
        for bad in [json.dumps(tampered),raw.replace('"version":1','"version":1,"version":1'),"x"*1048577,raw[:-1],raw.replace('"favorite":false','"favorite":false,"exe":"/tmp/secret.exe"')]:
            with self.assertRaises(Invalid):decode_backup(bad)
        for bad in [rows+rows,[{**rows[0],"exe":"/tmp/secret.exe"}],[{**rows[0],"favorite":1}],[{**rows[0],"source":"unknown"}]]:
            with self.assertRaises(Invalid):encode_backup(bad)

    def test_transaction_colliding_local_id_rolls_back(self):
        with tempfile.TemporaryDirectory() as td:
            lib=Library(pathlib.Path(td)/"library.db")
            lib.import_epic([{"appid":"EpicFixture","title":"Existing"}])
            conflict=lib.list()[0]["id"]
            rows=[{"source":"local","recordId":"f"*32,"title":"First","favorite":False},
                  {"source":"local","recordId":conflict,"title":"Collision","favorite":False}]
            with self.assertRaises(Invalid):import_library(lib,rows)
            self.assertEqual(len(lib.list()),1)

class BackupHTTP(unittest.TestCase):
    def test_download_preview_confirm_replay_and_runtime(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);source=Library(p/"source.db");source.add("Portable fixture");raw=export_library(source).decode()
            server,token=create_server(p/"target.db");worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start();base=f"http://127.0.0.1:{server.server_port}"
            def call(path,data=None,auth=True,origin=base):
                h={"X-Miora-Session":token} if auth else {}
                if data is not None:h.update({"Content-Type":"application/json","Origin":origin})
                req=urllib.request.Request(base+path,None if data is None else json.dumps(data).encode(),h)
                with urllib.request.urlopen(req,timeout=5) as r:return json.loads(r.read())
            try:
                with self.assertRaises(urllib.error.HTTPError):call("/api/backup/export",auth=False)
                with self.assertRaises(urllib.error.HTTPError):call("/api/backup/preview",{"text":raw},origin="https://example.invalid")
                with self.assertRaises(urllib.error.HTTPError):call("/api/backup/preview",{"path":"arbitrary"})
                with self.assertRaises(urllib.error.HTTPError):call("/api/backup/preview",{"text":"corrupted"})
                x=call("/api/backup/preview",{"text":raw});self.assertEqual(x["new"],1)
                self.assertEqual(call("/api/state")["runtime"]["records"],0)
                self.assertEqual(call("/api/backup/confirm",{"preview":x["preview"]}),{"added":1,"duplicates":0})
                with self.assertRaises(urllib.error.HTTPError):call("/api/backup/confirm",{"preview":x["preview"]})
                x=call("/api/backup/preview",{"text":raw});self.assertEqual(x["existing"],1)
                self.assertEqual(call("/api/backup/confirm",{"preview":x["preview"]}),{"added":0,"duplicates":1})
                state=call("/api/state");self.assertEqual(state["runtime"]["records"],1);self.assertEqual(state["runtime"]["connectedAccounts"],0);self.assertFalse(state["runtime"]["windowsVerified"])
                self.assertEqual(call("/api/backup/export")["records"],decode_backup(raw))
            finally:server.shutdown();server.server_close();worker.join()
