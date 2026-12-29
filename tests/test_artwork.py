"""Real localhost asset and preference checks; no browser/native claims."""
import hashlib
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from miora.core import Library
from miora.server import create_server

ASSET_SHA = "4b860c0c74445a679d0586cea63ac23e4de7c4801a461b4d2b524845dad61f23"

class ArtworkTests(unittest.TestCase):
    def test_actual_static_asset_and_setting(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"library.db";library=Library(path)
            key=library.add("Synthetic game");library.edit(key,"Synthetic edited",True)
            server,token=create_server(path)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def call(url,data=None,auth=True,origin=True,host=True):
                headers={"Host":f"127.0.0.1:{server.server_port}" if host else "example.invalid",
                         "Origin":base if origin else "https://bad.invalid"}
                if auth:headers["X-Miora-Session"]=token
                if data is not None:headers["Content-Type"]="application/json"
                conn=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                try:
                    conn.request("POST" if data is not None else "GET",url,
                                 None if data is None else json.dumps(data).encode(),headers)
                    r=conn.getresponse();return r.status,dict(r.getheaders()),r.read()
                finally:conn.close()
            try:
                status,h,raw=call("/hero-art.webp",auth=False)
                self.assertEqual(status,200);self.assertEqual(h["Content-Type"],"image/webp")
                self.assertEqual(hashlib.sha256(raw).hexdigest(),ASSET_SHA)
                self.assertEqual(len(raw),74274);self.assertTrue(raw.startswith(b"RIFF") and raw[8:12]==b"WEBP")
                self.assertIn("img-src 'self'",h["Content-Security-Policy"])
                self.assertEqual(h["X-Content-Type-Options"],"nosniff")
                self.assertEqual(call("/hero-art.webp",host=False)[0],403)
                self.assertEqual(call("/hero-art-original.png")[0],403)
                self.assertEqual(call("/miora-original-art/miora-imagegen-original.png")[0],403)
                self.assertEqual(call("/api/state",auth=False)[0],403)
                self.assertTrue(json.loads(call("/api/state")[2])["artwork"])
                for auth,origin in ((False,True),(True,False)):
                    self.assertEqual(call("/api/setting",{"key":"artwork","value":"no"},auth,origin)[0],403)
                self.assertEqual(call("/api/setting",{"key":"artwork","value":"remote-url"})[0],400)
                self.assertEqual(call("/api/setting",{"key":"artwork","value":"no"})[0],200)
                s=json.loads(call("/api/state")[2]);self.assertFalse(s["artwork"])
                self.assertEqual(s["games"][0]["title"],"Synthetic edited")
                self.assertTrue(s["games"][0]["favorite"])
                self.assertEqual(Library(path).setting("artwork"),"no")
                self.assertEqual(call("/api/setting",{"key":"artwork","value":"yes"})[0],200)
                self.assertTrue(json.loads(call("/api/state")[2])["artwork"])
            finally:server.shutdown();server.server_close();worker.join()
