import contextlib
import io
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from miora.bootstrap import data_directory, instance_lock, prepare_data, main, run, StartupError
from miora.core import Library

class BootstrapTests(unittest.TestCase):
    def test_real_entry_health_and_persistence(self):
        with tempfile.TemporaryDirectory() as td:
            path=pathlib.Path(td)/"Миора fixture"
            result=subprocess.run([sys.executable,"-m","miora.bootstrap","--data-dir",str(path),"--check"],capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn("authenticated loopback health OK",result.stdout)
            self.assertNotIn("http://",result.stdout)
            self.assertNotIn(str(path),result.stdout)
            self.assertIn("not verified",result.stdout)
            library=Library(path/"library.db"); key=library.add("Fixture")
            result=subprocess.run([sys.executable,"-m","miora.server","--data-dir",str(path),"--check"],capture_output=True,text=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(library.list()[0]["id"],key)
    def test_os_lock_released_and_no_second_instance(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);prepare_data(p)
            with instance_lock(p):
                result=subprocess.run([sys.executable,"-m","miora.bootstrap","--data-dir",td,"--check"],capture_output=True,text=True,timeout=15)
                self.assertEqual(result.returncode,1)
                self.assertIn("already running",result.stderr)
                self.assertFalse((p/"library.db").exists())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run(p,check=True),0)
    def test_corrupt_and_future_db_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/"library.db"
            p.write_bytes(b"NOT A DATABASE")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--data-dir",td,"--check"]),1)
            self.assertEqual(p.read_bytes(),b"NOT A DATABASE")
            p.unlink()
            with contextlib.closing(sqlite3.connect(p)) as c, c:c.execute("PRAGMA user_version=99")
            before=p.read_bytes()
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["--data-dir",td,"--check"]),1)
            self.assertEqual(p.read_bytes(),before)
    def test_browser_failure_releases_runtime_and_does_not_show_capability(self):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)
            with self.assertRaises(StartupError):
                run(p,opener=lambda _:False)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run(p,check=True),0)
    def test_relative_and_link_rejected(self):
        with self.assertRaises(StartupError):data_directory("relative")
        if os.name!="nt":
            with tempfile.TemporaryDirectory() as td:
                p=pathlib.Path(td);real=p/"real";real.mkdir();q=p/"alias";q.symlink_to(real,target_is_directory=True)
                with self.assertRaises(StartupError):prepare_data(q)
                (real/"library.db").symlink_to(p/"target")
                with self.assertRaises(StartupError):prepare_data(real)
                self.assertFalse((p/"target").exists())
