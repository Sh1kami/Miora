"""Isolated source-package lifecycle QA. Never downloads games or launches clients."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import queue
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import zipfile

SOURCE_COMMIT="5d3bc460fa8e5e825847fc4c881843fffa149328"
SOURCE_TREE="6823bcd895f4fef6260b4bb158de585f56518cc0"
VERSION="0.8.0"
ART_SHA="4b860c0c74445a679d0586cea63ac23e4de7c4801a461b4d2b524845dad61f23"

class QAError(RuntimeError):pass

def require(condition, label):
    if not condition:raise QAError(label)

def env_for(root):
    names={"PATH","SYSTEMROOT","WINDIR","COMSPEC","PATHEXT","PROGRAMFILES",
           "PROGRAMFILES(X86)","PROGRAMDATA","SYSTEMDRIVE","PROCESSOR_ARCHITECTURE",
           "NUMBER_OF_PROCESSORS","LANG","LC_ALL","LD_LIBRARY_PATH"}
    env={k:v for k,v in os.environ.items() if k.upper() in names}
    for key,subfolder in {"LOCALAPPDATA":"local-profile","APPDATA":"roaming-profile",
                          "USERPROFILE":"user-profile","HOME":"user-profile",
                          "TMP":"temp","TEMP":"temp","TMPDIR":"temp"}.items():
        path=root/subfolder;path.mkdir(exist_ok=True);env[key]=str(path)
    env.update({"NO_PROXY":"127.0.0.1,localhost","PYTHONUTF8":"1","PYTHONNOUSERSITE":"1"})
    return env

def run_checked(args,cwd,env=None,seconds=30,input_data=None):
    # Never print raw child logs (explicit developer no-browser emits capability).
    result=subprocess.run(args,cwd=cwd,env=env,input=input_data,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=seconds)
    require(result.returncode==0,"child failed: "+Path(args[0]).name)
    return result.stdout

def archive_copy(source,root,hosted):
    commit=run_checked(["git","rev-parse","HEAD"],source).decode().strip()
    tree=run_checked(["git","rev-parse","HEAD^{tree}"],source).decode().strip()
    require(tree==SOURCE_TREE,"source tree mismatch")
    if hosted:require(commit==SOURCE_COMMIT,"hosted source commit mismatch")
    archive=root/"source.zip"
    run_checked(["git","archive","--format=zip","--output="+str(archive),"HEAD"],source)
    destination=root/"Miora QA package with spaces";destination.mkdir()
    with zipfile.ZipFile(archive) as z:
        entries=z.infolist();require(len(entries)<100,"archive entry bound")
        names=set();size=0
        for item in entries:
            name=item.filename;p=PurePosixPath(name)
            require(not p.is_absolute() and ".." not in p.parts and ":" not in name
                    and "\\" not in name and all(x not in ("",".","..") for x in p.parts),"unsafe archive path")
            canonical=name.rstrip("/").casefold()
            require(canonical not in names,"duplicate archive path");names.add(canonical)
            mode=item.external_attr>>16
            require(stat.S_IFMT(mode) in (0,stat.S_IFREG,stat.S_IFDIR),"nonregular archive member")
            size+=item.file_size;require(size<2_000_000 and item.file_size<300_000,"archive size bound")
        for item in entries:
            target=destination.joinpath(*PurePosixPath(item.filename).parts)
            if item.is_dir():target.mkdir(parents=True,exist_ok=True)
            else:
                target.parent.mkdir(parents=True,exist_ok=True)
                target.write_bytes(z.read(item))
    require(not (destination/".git").exists(),"archive should contain no repository metadata")
    require((destination/"Start-Miora.cmd").is_file() and (destination/"Check-Miora.cmd").is_file(),"launcher omitted")
    require(hashlib.sha256((destination/"miora/web/hero-art.webp").read_bytes()).hexdigest()==ART_SHA,"art asset hash mismatch")
    return destination

def api(port,token,path,data=None,auth=True,origin=True):
    base=f"http://127.0.0.1:{port}"
    headers={"Origin":base if origin else "https://example.invalid"}
    if auth:headers["X-Miora-Session"]=token
    if data is not None:headers["Content-Type"]="application/json"
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=5)
    try:
        conn.request("POST" if data is not None else "GET",path,None if data is None else json.dumps(data).encode(),headers)
        r=conn.getresponse();return r.status,r.read(1024*1024+1)
    finally:conn.close()

def run_lifecycle(package,env,launcher,hosted):
    check=launcher+["-E","-s","-B","-m","miora.bootstrap","--check"]
    if hosted:
        # Actual user-facing diagnostic .cmd, invoking the installed Python
        # launcher. Feed newline to dismiss its final pause. No GUI is opened.
        result=subprocess.run(["cmd.exe","/d","/c","Check-Miora.cmd"],cwd=package,env=env,
                              input=b"\r\n",stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=30)
        require(result.returncode==0,"Check-Miora.cmd failed")
        require(b"authenticated loopback health OK" in result.stdout,"diagnostic witness missing")
        print("PASS actual Check-Miora.cmd in clean extracted directory")
    else:
        run_checked(check,package,env)
        print("PASS Linux rehearsal diagnostic CLI (not cmd)")
    db=Path(env["LOCALAPPDATA"])/"Miora"/"library.db"
    require(db.is_file(),"deterministic local data missing")
    # Capture only a transient capability in harness memory, never relay raw
    # stdout; no default browser or provider application is started.
    proc=subprocess.Popen(launcher+["-E","-s","-B","-m","miora.bootstrap","--no-browser"],
                          cwd=package,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    try:
        q=queue.Queue()
        def first():q.put(proc.stdout.readline())
        threading.Thread(target=first,daemon=True).start()
        try:line=q.get(timeout=20)
        except queue.Empty:raise QAError("bootstrap readiness timeout") from None
        match=re.fullmatch(rb"http://127\.0\.0\.1:([0-9]{1,5})/#([A-Za-z0-9_-]{43})\s*",line)
        require(match is not None,"loopback capability handoff not ready")
        port=int(match.group(1));token=match.group(2).decode("ascii")
        require(api(port,token,"/api/health",auth=False)[0]==403,"missing auth accepted")
        status,raw=api(port,token,"/api/health")
        require(status==200 and json.loads(raw)=={"status":"ok","version":VERSION,"schema":2},"health mismatch")
        status,raw=api(port,token,"/hero-art.webp",auth=False)
        require(status==200 and hashlib.sha256(raw).hexdigest()==ART_SHA,"served artwork mismatch")
        status,raw=api(port,token,"/api/state")
        state=json.loads(raw);require(status==200 and state["games"]==[],"not clean library")
        require(state["runtime"]["connectedAccounts"]==0 and not state["runtime"]["windowsVerified"],"false account or Windows claim")
        require(not state["project"]["update"]["recorded_release"]["canInstall"],"unsigned update enabled")
        project=state["project"]
        require(project["repository"]=="https://github.com/Sh1kami/Miora"
                and project["site"]=="https://sh1kami.github.io/Miora/"
                and project["site_live"] is True,"fixed public project links mismatch")
        require(project["known_release_tag"]=="v0.1.0-dev-preview.1"
                and project["known_release_commit"]=="7b382ae8650ccce7f27f2edf524e13bb73780929",
                "recorded source release linkage mismatch")
        require(not project["update"]["automatic_check"]
                and not project["update"]["live_checked"]
                and not project["update"]["trusted_package_verifier"],"unapproved updater state")
        require(api(port,token,"/api/add",{"title":"Synthetic QA"},origin=False)[0]==403,"foreign origin write accepted")
        status,raw=api(port,token,"/api/add",{"title":"Synthetic QA"})
        key=json.loads(raw)["id"];require(status==200,"create local fixture")
        require(api(port,token,"/api/edit",{"id":key,"title":"Synthetic edited","favorite":True})[0]==200,"edit fixture")
        require(api(port,token,"/api/steam/client",{"action":"open"})[0]==400,"default-off Steam rejected incorrectly")
        backup=json.loads(api(port,token,"/api/backup/export")[1])
        require("Synthetic edited" in json.dumps(backup) and "exe" not in json.dumps(backup),"portable copy mismatch")
        second=subprocess.run(check,cwd=package,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=20)
        require(second.returncode!=0 and b"locked" in second.stdout,"concurrent process admitted")
        print("PASS actual local HTTP auth, state/CRUD, backup, artwork, blocked provider and second-process lock")
    finally:
        # Deliberate abrupt process exit in disposable runner, then prove OS
        # lock release and durable SQLite recovery. No user processes touched.
        if proc.poll() is None:proc.terminate()
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
        if proc.stdout:proc.stdout.close()
    run_checked(check,package,env)
    # Reuse actual SQLite read in separate packaged interpreter (no game launch).
    code="from miora.core import Library;from miora.bootstrap import data_directory;l=Library(data_directory()/'library.db');rows=l.list();assert len(rows)==1 and rows[0]['title']=='Synthetic edited' and rows[0]['favorite'] and not rows[0]['launchable']"
    run_checked(launcher+["-E","-s","-B","-c",code],package,env)
    print("PASS abrupt exit, restart, lock recovery and persistent local library")

# Keep unittest child logs private, but disclose the exact approved test IDs and
# exception classes/numeric OS codes/bounded allowlisted module and line labels. Never disclose messages, raw tracebacks,
# capability, paths, command arguments, fixture data, or raw child stdout.
QA_TEST_IDS = ['test_artwork.ArtworkTests.test_actual_static_asset_and_setting', 'test_bootstrap.BootstrapTests.test_browser_failure_releases_runtime_and_does_not_show_capability', 'test_bootstrap.BootstrapTests.test_corrupt_and_future_db_preserved', 'test_bootstrap.BootstrapTests.test_os_lock_released_and_no_second_instance', 'test_bootstrap.BootstrapTests.test_real_entry_health_and_persistence', 'test_bootstrap.BootstrapTests.test_relative_and_link_rejected', 'test_epic_local.EpicHTTP.test_selected_consent_cross_source_replay_and_no_paths', 'test_epic_local.EpicMetadata.test_allowlist_and_conflicts', 'test_epic_local.EpicMetadata.test_invalid_app_or_json', 'test_epic_local.EpicMetadata.test_provider_dedupe_distinct_and_preserve', 'test_miora.TestEntry.test_http_entry_and_crud', 'test_miora.TestLibrary.test_persist_and_remove_without_files', 'test_miora.TestLibrary.test_rejected_paths', 'test_portable_backup.BackupHTTP.test_download_preview_confirm_replay_and_runtime', 'test_portable_backup.PortableBackup.test_corrupt_unknown_duplicate_oversize', 'test_portable_backup.PortableBackup.test_roundtrip_portable_and_preserve', 'test_portable_backup.PortableBackup.test_transaction_colliding_local_id_rolls_back', 'test_project.ProjectHTTP.test_project_status_and_reminder_persistence_no_side_effect', 'test_project.ProjectPolicy.test_release_fixture_never_authorizes_install', 'test_project.ProjectPolicy.test_verified_public_links_and_no_update_claim', 'test_steam_handoff.HandoffTests.test_real_http_opt_in_scope_and_disabled', 'test_steam_handoff.HandoffTests.test_signature_registration_and_fixed_spawn', 'test_steam_handoff.HandoffTests.test_typed_and_registry', 'test_steam_local.SteamHTTP.test_preview_confirmation_replay_no_arbitrary_path', 'test_steam_local.SteamMetadata.test_migrate_and_deduplicate_preserve_edit', 'test_steam_local.SteamMetadata.test_read_only_bounded_preview', 'test_steam_local.SteamMetadata.test_reject_malformed_and_duplicate_fields']
QA_ERROR_TYPES = ['AssertionError', 'AttributeError', 'BadStatusLine', 'BrokenPipeError', 'CalledProcessError', 'ConnectionAbortedError', 'ConnectionRefusedError', 'ConnectionResetError', 'DatabaseError', 'FileNotFoundError', 'HTTPError', 'ImportError', 'IncompleteRead', 'IntegrityError', 'Invalid', 'OSError', 'OperationalError', 'PermissionError', 'RemoteDisconnected', 'RuntimeError', 'StartupError', 'TimeoutError', 'TimeoutExpired', 'TypeError', 'URLError', 'UnicodeDecodeError', 'UnicodeEncodeError', 'UnicodeError', 'ValueError']
QA_FRAME_MODULES = ['test_artwork', 'test_bootstrap', 'test_epic_local', 'test_miora', 'test_portable_backup', 'test_project', 'test_steam_handoff', 'test_steam_local', 'miora.server', 'miora.core', 'miora.manifest_scan', 'miora.steam_local', 'miora.epic_local', 'http.client', 'urllib.request', 'socket', 'socketserver', 'http.server', 'ssl', 'unittest.case']
REGRESSION_CHILD = 'import contextlib,io,json,unittest\nIDS = [\'test_artwork.ArtworkTests.test_actual_static_asset_and_setting\', \'test_bootstrap.BootstrapTests.test_browser_failure_releases_runtime_and_does_not_show_capability\', \'test_bootstrap.BootstrapTests.test_corrupt_and_future_db_preserved\', \'test_bootstrap.BootstrapTests.test_os_lock_released_and_no_second_instance\', \'test_bootstrap.BootstrapTests.test_real_entry_health_and_persistence\', \'test_bootstrap.BootstrapTests.test_relative_and_link_rejected\', \'test_epic_local.EpicHTTP.test_selected_consent_cross_source_replay_and_no_paths\', \'test_epic_local.EpicMetadata.test_allowlist_and_conflicts\', \'test_epic_local.EpicMetadata.test_invalid_app_or_json\', \'test_epic_local.EpicMetadata.test_provider_dedupe_distinct_and_preserve\', \'test_miora.TestEntry.test_http_entry_and_crud\', \'test_miora.TestLibrary.test_persist_and_remove_without_files\', \'test_miora.TestLibrary.test_rejected_paths\', \'test_portable_backup.BackupHTTP.test_download_preview_confirm_replay_and_runtime\', \'test_portable_backup.PortableBackup.test_corrupt_unknown_duplicate_oversize\', \'test_portable_backup.PortableBackup.test_roundtrip_portable_and_preserve\', \'test_portable_backup.PortableBackup.test_transaction_colliding_local_id_rolls_back\', \'test_project.ProjectHTTP.test_project_status_and_reminder_persistence_no_side_effect\', \'test_project.ProjectPolicy.test_release_fixture_never_authorizes_install\', \'test_project.ProjectPolicy.test_verified_public_links_and_no_update_claim\', \'test_steam_handoff.HandoffTests.test_real_http_opt_in_scope_and_disabled\', \'test_steam_handoff.HandoffTests.test_signature_registration_and_fixed_spawn\', \'test_steam_handoff.HandoffTests.test_typed_and_registry\', \'test_steam_local.SteamHTTP.test_preview_confirmation_replay_no_arbitrary_path\', \'test_steam_local.SteamMetadata.test_migrate_and_deduplicate_preserve_edit\', \'test_steam_local.SteamMetadata.test_read_only_bounded_preview\', \'test_steam_local.SteamMetadata.test_reject_malformed_and_duplicate_fields\']\nTYPES = [\'AssertionError\', \'AttributeError\', \'BadStatusLine\', \'BrokenPipeError\', \'CalledProcessError\', \'ConnectionAbortedError\', \'ConnectionRefusedError\', \'ConnectionResetError\', \'DatabaseError\', \'FileNotFoundError\', \'HTTPError\', \'ImportError\', \'IncompleteRead\', \'IntegrityError\', \'Invalid\', \'OSError\', \'OperationalError\', \'PermissionError\', \'RemoteDisconnected\', \'RuntimeError\', \'StartupError\', \'TimeoutError\', \'TimeoutExpired\', \'TypeError\', \'URLError\', \'UnicodeDecodeError\', \'UnicodeEncodeError\', \'UnicodeError\', \'ValueError\']\nMODULES = [\'test_artwork\', \'test_bootstrap\', \'test_epic_local\', \'test_miora\', \'test_portable_backup\', \'test_project\', \'test_steam_handoff\', \'test_steam_local\', \'miora.server\', \'miora.core\', \'miora.manifest_scan\', \'miora.steam_local\', \'miora.epic_local\', \'http.client\', \'urllib.request\', \'socket\', \'socketserver\', \'http.server\', \'ssl\', \'unittest.case\']\nclass SafeResult(unittest.TestResult):\n    def __init__(self):\n        super().__init__();self.ids=[];self.safe_errors=[]\n    def startTest(self,test):\n        super().startTest(test)\n        self.ids.append(test.id() if test.id() in IDS else "unrecognized-test")\n    def record(self,test,err,kind):\n        exc=err[1];name=type(exc).__name__\n        fields={"test":test.id() if test.id() in IDS else "unrecognized-test",\n                "kind":kind,"exception":name if name in TYPES else "Other"}\n        for k in ("errno","winerror"):\n            value=getattr(exc,k,None)\n            if type(value) is int and 0<=value<=65535:fields[k]=value\n        frames=[]\n        tb=err[2]\n        while tb is not None:\n            module=tb.tb_frame.f_globals.get("__name__")\n            line=tb.tb_lineno\n            if type(module) is str and module in MODULES and type(line) is int and 1<=line<=100000:\n                frames.append({"module":module,"line":line})\n            tb=tb.tb_next\n        fields["frames"]=frames[-16:]\n        self.safe_errors.append(fields)\n    def addError(self,test,err):\n        super().addError(test,err);self.record(test,err,"error")\n    def addFailure(self,test,err):\n        super().addFailure(test,err);self.record(test,err,"failure")\n    def addSubTest(self,test,subtest,err):\n        super().addSubTest(test,subtest,err)\n        if err is not None:self.record(test,err,"subtest")\nresult=SafeResult()\ntry:\n    with contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):\n        suite=unittest.defaultTestLoader.discover("tests")\n        suite.run(result)\n    report={"tests":result.testsRun,"ids":sorted(result.ids),"failures":len(result.failures),"errors":len(result.errors),\n            "skips":len(result.skipped),"expected_failures":len(result.expectedFailures),"unexpected_successes":len(result.unexpectedSuccesses),\n            "details":result.safe_errors,"runner_ok":True}\nexcept Exception:\n    report={"runner_ok":False}\nprint(json.dumps(report,sort_keys=True))\n'

def run_regressions(package,env,launcher):
    print("START exact 27 source regression tests",flush=True)
    child=subprocess.run(launcher+["-E","-s","-B","-c",REGRESSION_CHILD],
                         cwd=package,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
    require(child.returncode==0,"regression harness child exit")
    try:report=json.loads(child.stdout)
    except (ValueError,UnicodeError):raise QAError("regression harness result invalid") from None
    fields={"tests","ids","failures","errors","skips","expected_failures","unexpected_successes","details","runner_ok"}
    require(isinstance(report,dict) and set(report)==fields and report["runner_ok"] is True,"regression harness schema invalid")
    for key in ("tests","failures","errors","skips","expected_failures","unexpected_successes"):
        require(type(report[key]) is int and 0<=report[key]<=1000,"regression count invalid")
    require(isinstance(report["ids"],list) and all(x in QA_TEST_IDS or x=="unrecognized-test" for x in report["ids"]),"regression test identity invalid")
    require(isinstance(report["details"],list) and len(report["details"])<=100,"regression detail count invalid")
    for row in report["details"]:
        require(isinstance(row,dict) and {"test","kind","exception","frames"}<=set(row)<={"test","kind","exception","errno","winerror","frames"},"regression detail invalid")
        require(row["test"] in QA_TEST_IDS or row["test"]=="unrecognized-test","regression detail id invalid")
        require(row["kind"] in {"error","failure","subtest"} and row["exception"] in set(QA_ERROR_TYPES)|{"Other"},"regression error category invalid")
        require(all(type(row[k]) is int and 0<=row[k]<=65535 for k in ("errno","winerror") if k in row),"regression OS code invalid")
        require(isinstance(row["frames"],list) and len(row["frames"])<=16,"regression frame count invalid")
        for frame in row["frames"]:
            require(isinstance(frame,dict) and set(frame)=={"module","line"} and frame["module"] in QA_FRAME_MODULES
                    and type(frame["line"]) is int and 1<=frame["line"]<=100000,"regression frame label invalid")
        print("FAIL approved regression:",json.dumps(row,sort_keys=True),flush=True)
    print("REGRESSION counts:",json.dumps({k:report[k] for k in ("tests","failures","errors","skips","expected_failures","unexpected_successes")},sort_keys=True),flush=True)
    require(report["tests"]==27 and report["ids"]==QA_TEST_IDS and
            not any(report[k] for k in ("failures","errors","skips","expected_failures","unexpected_successes")) and not report["details"],
            "exact source regression gate failed")
    print("PASS 27 existing source regression tests using only synthetic providers",flush=True)

def main():
    args=argparse.ArgumentParser()
    args.add_argument("--source",required=True,type=Path)
    mode=args.add_mutually_exclusive_group(required=True)
    mode.add_argument("--hosted-windows",action="store_true");mode.add_argument("--linux-rehearsal",action="store_true")
    a=args.parse_args()
    require(re.fullmatch(r"[0-9a-f]{40}",SOURCE_COMMIT) is not None and re.fullmatch(r"[0-9a-f]{40}",SOURCE_TREE) is not None,"approved exact source pins required")
    if a.hosted_windows:
        require(os.name=="nt" and os.environ.get("GITHUB_ACTIONS")=="true"
                and os.environ.get("RUNNER_OS")=="Windows" and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted",
                "refusing any non-GitHub-hosted Windows run")
        launcher=["py","-3"]
    else:
        require(os.name=="posix","Linux rehearsal only");launcher=[sys.executable]
    with tempfile.TemporaryDirectory(prefix="miora-qa-") as td:
        root=Path(td);env=env_for(root)
        package=archive_copy(a.source.resolve(),root,a.hosted_windows)
        print("PASS exact source tree and bounded clean source extraction")
        if a.hosted_windows:
            run_checked(launcher+["-E","-s","-B","-c","import sys,tkinter;assert sys.version_info>=(3,11);assert tkinter.Tcl().eval('info patchlevel')"],package,env)
            print("PASS preinstalled Python launcher and Tcl/Tk import (not interactive picker)")
        run_lifecycle(package,env,launcher,a.hosted_windows)
        # Existing tests include synthetic Steam registration/signature/spawn
        # injection and local Steam/Epic metadata parser fixtures. No real
        # provider process, account or registry is contacted.
        run_regressions(package,env,launcher)
    print("NOT VERIFIED: normal Start-Miora browser opening, interactive native picker, actual signed Steam, installer/signing, native client/UI; no real clients accessed.")

if __name__=="__main__":
    try:main()
    except (QAError,OSError,subprocess.SubprocessError,ValueError,KeyError):
        # No capability, command arguments or environment logged; exceptions
        # can contain child output in some Python APIs.
        sys.exit("QA failed; inspect isolated gate without exposing capabilities.")
