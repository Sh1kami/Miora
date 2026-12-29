"""Project info, explicit browser handoff, and non-executing update policy."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from urllib.parse import urlsplit,parse_qs
from miora.core import Library
from miora.project import REPOSITORY,project_status,release_policy
from miora.server import create_server

class ProjectPolicy(unittest.TestCase):
    def test_verified_public_links_and_no_update_claim(self):
        p=project_status()
        self.assertTrue(p["site_live"])
        self.assertEqual(p["site"],"https://sh1kami.github.io/Miora/")
        self.assertEqual(p["site_source"],REPOSITORY+"/tree/gh-pages")
        self.assertEqual(p["known_release_tag"],"v0.1.0-dev-preview.1")
        for kind,url in p["feedback"].items():
            parsed=urlsplit(url)
            self.assertEqual(parsed.scheme,"https");self.assertEqual(parsed.netloc,"github.com")
            self.assertEqual(parsed.path,"/Sh1kami/Miora/issues/new")
            self.assertEqual(set(parse_qs(parsed.query)),{"title"})
            self.assertEqual(parse_qs(parsed.query)["title"],["[Баг] " if kind=="bug" else "[Идея] "])
        u=p["update"]
        self.assertFalse(u["live_checked"]);self.assertFalse(u["automatic_check"])
        self.assertFalse(u["trusted_package_verifier"])
        self.assertEqual(u["recorded_release"]["classification"],"source_only")
        self.assertFalse(u["recorded_release"]["canInstall"])
    def test_release_fixture_never_authorizes_install(self):
        valid={"tag_name":"v0.2.0-dev-preview.1","html_url":REPOSITORY+"/releases/tag/v0.2.0-dev-preview.1","draft":False,"assets":[]}
        self.assertEqual(release_policy(valid)["classification"],"source_only")
        candidate={**valid,"assets":[{"name":"Miora.exe","browser_download_url":"https://example.invalid/exe","signature":"claimed","verified":True}]}
        result=release_policy(candidate)
        self.assertEqual(result["classification"],"unverified_assets")
        self.assertFalse(result["canInstall"]);self.assertNotIn("assets",result)
        for bad in [None,{"tag_name":"../exe"}, {**valid,"draft":True},{**valid,"html_url":"https://example.invalid"},
                    {**valid,"assets":[{}]*101},{**valid,"assets":"bad"}]:
            result=release_policy(bad)
            self.assertFalse(result["canInstall"]);self.assertIsNone(result["candidate"])

class ProjectHTTP(unittest.TestCase):
    def test_project_status_and_reminder_persistence_no_side_effect(self):
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/"library.db";l=Library(path);l.add("Fixture")
            server,token=create_server(path);worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            base=f"http://127.0.0.1:{server.server_port}"
            def call(url,data=None,auth=True,origin=True):
                h={"Origin":base if origin else "https://bad.invalid"}
                if auth:h["X-Miora-Session"]=token
                if data is not None:h["Content-Type"]="application/json"
                c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5)
                try:
                    c.request("POST" if data is not None else "GET",url,None if data is None else json.dumps(data).encode(),h)
                    r=c.getresponse();raw=r.read();return r.status,raw
                finally:c.close()
            try:
                self.assertEqual(call("/api/state",auth=False)[0],403)
                state=json.loads(call("/api/state")[1]);self.assertFalse(state["starReminderDismissed"])
                self.assertEqual(state["project"],project_status())
                self.assertIn(b'data-page="about"',call("/")[1])
                for auth,origin in [(False,True),(True,False)]:
                    self.assertEqual(call("/api/setting",{"key":"starReminderDismissed","value":"yes"},auth,origin)[0],403)
                self.assertEqual(call("/api/setting",{"key":"starReminderDismissed","value":"bad"})[0],400)
                self.assertEqual(call("/api/setting",{"key":"starReminderDismissed","value":"yes"})[0],200)
                self.assertTrue(json.loads(call("/api/state")[1])["starReminderDismissed"])
                self.assertEqual(Library(path).setting("starReminderDismissed"),"yes")
                self.assertEqual(len(Library(path).list()),1)
                for endpoint in ("/api/update/install","/api/update/download","/api/feedback/submit","/api/github/star"):
                    self.assertEqual(call(endpoint,{"url":"https://example.invalid","token":"synthetic"})[0],400)
            finally:server.shutdown();server.server_close();worker.join()
