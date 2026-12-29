"""Minimal local web shell. No remote IPC or remote content in privileged view."""
import json, secrets, os, threading, time
from pathlib import Path
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .core import Library, Invalid, validate_exe
from .bootstrap import VERSION
from .project import project_status
from .steam_handoff import SteamHandoff
from .providers import list_providers
from .steam_local import scan_manifest_directory as scan_steam
from .epic_local import scan_manifest_directory as scan_epic
from .portable_backup import decode_backup,export_library,preview_library,import_library
WEB=Path(__file__).parent/"web"
ASSETS={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","text/javascript; charset=utf-8"),"/style.css":("style.css","text/css; charset=utf-8"),"/hero-art.webp":("hero-art.webp","image/webp")}

def create_server(db,port=0,*,steam_directory_picker=None,epic_directory_picker=None,steam_handoff=None):
    client=steam_handoff or SteamHandoff()
    library=Library(db); token=secrets.token_urlsafe(32)
    selections={}; previews={"steam":{},"epic":{}}; backup_previews={}; lock=threading.Lock()
    scanner={"steam":scan_steam,"epic":scan_epic}
    pickers={"steam":steam_directory_picker,"epic":epic_directory_picker}
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,code,body,mime):
            self.send_response(code);self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; connect-src 'self'")
            self.end_headers();self.wfile.write(body)
        def json(self,code,data):self.send(code,json.dumps(data,ensure_ascii=False).encode(),"application/json; charset=utf-8")
        def host_ok(self):return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def access(self,write=False):
            expected=f"http://127.0.0.1:{self.server.server_port}"
            return self.host_ok() and secrets.compare_digest(self.headers.get("X-Miora-Session",""),token) and (not write or self.headers.get("Origin")==expected)
        def do_GET(self):
            if not self.host_ok():return self.json(403,{"error":"Недопустимый адрес."})
            p=urlsplit(self.path).path
            if p in ASSETS:
                name,mime=ASSETS[p];return self.send(200,(WEB/name).read_bytes(),mime)
            if not self.access():return self.json(403,{"error":"Недопустимый запрос."})
            if p=="/api/health":
                try:
                    with library.connect() as db: schema=db.execute("PRAGMA user_version").fetchone()[0]
                    if schema!=2:return self.json(503,{"status":"unavailable"})
                    return self.json(200,{"status":"ok","version":VERSION,"schema":schema})
                except Exception:return self.json(503,{"status":"unavailable"})
            if p=="/api/backup/export":
                try:return self.send(200,export_library(library),"application/json; charset=utf-8")
                except Invalid:return self.json(400,{"error":"Копия слишком велика или содержит неподдерживаемые данные."})
                except Exception:return self.json(500,{"error":"Не удалось подготовить копию."})
            if p!="/api/state":return self.json(403,{"error":"Недопустимый запрос."})
            games=library.list()
            self.json(200,{"games":games,"providers":list_providers(),"motion":library.setting("motion"),"started":library.setting("started")=="yes","artwork":library.setting("artwork")=="yes","starReminderDismissed":library.setting("starReminderDismissed")=="yes","project":project_status(),"nativePicker":os.name=="nt","steamHandoffEnabled":library.setting("steamHandoff")=="yes","steamHandoffPlatform":os.name=="nt",
                           "runtime":{"version":VERSION,"storage":"local-sqlite","databaseSchema":2,"records":len(games),"connectedAccounts":0,"networkProviders":False,"windowsVerified":False}})
        def do_POST(self):
            if not self.access(True):return self.json(403,{"error":"Недопустимый запрос."})
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=(2500000 if urlsplit(self.path).path=="/api/backup/preview" else 32768 if urlsplit(self.path).path=="/api/steam/confirm" else 270000 if urlsplit(self.path).path=="/api/epic/confirm" else 8192) or self.headers.get_content_type()!="application/json":raise Invalid("Некорректный запрос.")
                data=json.loads(self.rfile.read(n))
                if not isinstance(data,dict):raise Invalid("Некорректный запрос.")
                p=urlsplit(self.path).path
                allowed={"/api/add":{"title","selection"},"/api/edit":{"id","title","favorite"},"/api/remove":{"id"},"/api/launch":{"id"},"/api/choose":set(),"/api/setting":{"key","value"},"/api/steam/choose":set(),"/api/steam/confirm":{"preview","appids"},"/api/epic/choose":set(),"/api/epic/confirm":{"preview","appids"},"/api/backup/preview":{"text"},"/api/backup/confirm":{"preview"},"/api/steam/client":{"action","id"}}
                if p not in allowed or set(data)-allowed[p]:raise Invalid("Некорректный запрос.")
                if p=="/api/steam/client":
                    if library.setting("steamHandoff")!="yes":raise Invalid("Передача Steam отключена.")
                    action=data.get("action");appid=None
                    if action=="run":
                        game_id=data.get("id")
                        if not isinstance(game_id,str):raise Invalid("Нужна локальная запись.")
                        with library.connect() as db:
                            record=db.execute("SELECT external_id FROM games WHERE id=? AND source='steam'",(game_id,)).fetchone()
                        if not record:raise Invalid("Запись Steam не найдена.")
                        appid=record[0]
                    elif action not in ("open","tray") or "id" in data:raise Invalid("Недопустимое действие.")
                    return self.json(200,client.transfer(action,appid))
                if p=="/api/backup/preview":
                    rows=decode_backup(data.get("text"))
                    result=preview_library(library,rows)
                    with lock:
                        key=secrets.token_urlsafe(24);backup_previews.clear()
                        backup_previews[key]=(time.monotonic()+600,rows)
                    return self.json(200,{"preview":key,**result})
                if p=="/api/backup/confirm":
                    key=data.get("preview")
                    if not isinstance(key,str):raise Invalid("Некорректное подтверждение.")
                    with lock:
                        record=backup_previews.pop(key,None)
                        if not record or time.monotonic()>record[0]:raise Invalid("Предпросмотр недействителен.")
                    return self.json(200,import_library(library,record[1]))
                if p in {"/api/steam/choose","/api/epic/choose"}:
                    source=p.split("/")[2];picker=pickers[source]
                    if os.name!="nt" and picker is None:raise Invalid("Выбор папки доступен в Windows.")
                    with lock:
                        if picker is not None:
                            selected=picker()
                        else:
                            from tkinter import Tk,filedialog
                            r=Tk();r.withdraw()
                            try: selected=filedialog.askdirectory(title="Выберите папку "+("steamapps" if source=="steam" else "Epic Manifests")+" (только чтение)",mustexist=True)
                            finally:r.destroy()
                        if not selected:return self.json(200,{"preview":None,"games":[],"skipped":0})
                        result=scanner[source](selected)
                        key=secrets.token_urlsafe(24);previews[source].clear()
                        previews[source][key]=(time.monotonic()+600,{row["appid"]:row for row in result["games"]})
                    return self.json(200,{"preview":key,**result})
                if p in {"/api/steam/confirm","/api/epic/confirm"}:
                    source=p.split("/")[2];key=data.get("preview"); ids=data.get("appids")
                    if not isinstance(key,str) or not isinstance(ids,list) or not ids or len(ids)>2000 or any(not isinstance(i,str) for i in ids) or len(set(ids))!=len(ids):raise Invalid("Некорректное подтверждение.")
                    with lock:
                        record=previews[source].pop(key,None)
                        if not record or time.monotonic()>record[0] or any(i not in record[1] for i in ids):raise Invalid("Предпросмотр недействителен.")
                        preview=record[1]
                    return self.json(200,library.import_metadata(source,[preview[i] for i in ids]))
                if p=="/api/choose":
                    if os.name!="nt":raise Invalid("Выбор EXE доступен в Windows.")
                    from tkinter import Tk,filedialog
                    with lock:
                        r=Tk();r.withdraw()
                        try: selected=filedialog.askopenfilename(title="Выберите игру",filetypes=[("Game executable","*.exe")])
                        finally:r.destroy()
                        if not selected:return self.json(200,{"selection":None})
                        selected=validate_exe(selected);key=secrets.token_urlsafe(24)
                        selections.clear();selections[key]=selected
                    return self.json(200,{"selection":key,"filename":Path(selected).name})
                if p=="/api/add":
                    k=data.get("selection");path=None
                    if k is not None:
                        if not isinstance(k,str):raise Invalid("Выберите файл снова.")
                        with lock:path=selections.pop(k,None)
                        if not path:raise Invalid("Выберите файл снова.")
                    return self.json(200,{"id":library.add(data.get("title"),path)})
                if p=="/api/edit":library.edit(data.get("id"),data.get("title"),data.get("favorite"))
                if p=="/api/remove":library.remove(data.get("id"))
                if p=="/api/launch":library.launch(data.get("id"))
                if p=="/api/setting":library.setting(data.get("key"),data.get("value"))
                self.json(200,{"ok":True})
            except (Invalid,ValueError,TypeError):self.json(400,{"error":"Некорректные данные или действие недоступно."})
            except Exception:self.json(500,{"error":"Локальная операция не выполнена."})
    http=ThreadingHTTPServer(("127.0.0.1",port),Handler);http.daemon_threads=True
    return http,token

def main():
    from .bootstrap import main as start
    return start()
if __name__=="__main__":raise SystemExit(main())
