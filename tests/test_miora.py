import tempfile, pathlib, unittest, threading, urllib.request, urllib.error, json
from miora.core import Library, Invalid
from miora.server import create_server
class TestLibrary(unittest.TestCase):
    def test_persist_and_remove_without_files(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);exe=p/"game.exe";exe.write_bytes(b"fixture");l=Library(p/"library.db")
            k=l.add("Тестовая игра",str(exe));l.edit(k,"Новое имя",True)
            with self.assertRaises(Invalid):l.add("Дубликат",str(exe))
            l=Library(p/"library.db");self.assertEqual(l.list()[0]["title"],"Новое имя");self.assertTrue(l.list()[0]["favorite"]);self.assertEqual(l.list()[0]["license"],"unknown")
            l.remove(k);self.assertTrue(exe.exists());self.assertEqual(l.list(),[])
    def test_rejected_paths(self):
        with tempfile.TemporaryDirectory() as td:
            l=Library(pathlib.Path(td)/"db")
            for value in ["relative.exe","/missing.exe","https://example.com/thing.exe"]:
                with self.assertRaises(Invalid):l.add("Fixture",value)
class TestEntry(unittest.TestCase):
    def test_http_entry_and_crud(self):
        with tempfile.TemporaryDirectory() as td:
            server,token=create_server(pathlib.Path(td)/"library.db")
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def call(path,data=None,auth=True,origin=True):
                h={"X-Miora-Session":token} if auth else {}
                if data is not None:h.update({"Content-Type":"application/json","Origin":base if origin else "https://example.invalid"})
                req=urllib.request.Request(base+path,None if data is None else json.dumps(data).encode(),h)
                with urllib.request.urlopen(req,timeout=5) as r:return r.read()
            try:
                self.assertIn(b"Miora",call("/"));self.assertIn(b"api",call("/app.js"))
                for auth,origin in [(False,True),(True,False)]:
                    with self.assertRaises(urllib.error.HTTPError) as e:call("/api/add",{"title":"Reject"},auth,origin)
                    self.assertEqual(e.exception.code,403)
                with self.assertRaises(urllib.error.HTTPError):call("/api/add",{"title":"Reject","exe":"/tmp/fake.exe"})
                state=json.loads(call("/api/state"));self.assertFalse(state["started"]);self.assertTrue(all(x["account"]=="not_connected" for x in state["providers"]))
                k=json.loads(call("/api/add",{"title":"Тестовая игра","selection":None}))["id"]
                call("/api/edit",{"id":k,"title":"Исправлено","favorite":True});call("/api/setting",{"key":"started","value":"yes"})
                state=json.loads(call("/api/state"));self.assertEqual(state["games"][0]["title"],"Исправлено");self.assertTrue(state["started"]);self.assertFalse(state["games"][0]["launchable"])
                call("/api/remove",{"id":k});self.assertEqual(json.loads(call("/api/state"))["games"],[])
            finally:server.shutdown();server.server_close();worker.join()
if __name__=="__main__":unittest.main()
