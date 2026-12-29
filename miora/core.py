"""Local SQLite catalogue. No remote sync, account or license claim."""
import sqlite3, uuid, datetime, os, subprocess, stat
from pathlib import Path
from contextlib import contextmanager

class Invalid(ValueError): pass

def validate_title(value):
    if not isinstance(value,str) or not value.strip() or len(value.strip())>120 or any(ord(c)<32 for c in value):
        raise Invalid("Введите название длиной 1–120 символов.")
    return value.strip()

def validate_exe(value):
    if not isinstance(value,str) or not value or len(value)>4096:
        raise Invalid("Выберите существующий EXE.")
    p=Path(value)
    if not p.is_absolute() or p.suffix.lower()!=".exe" or p.is_symlink():
        raise Invalid("Допускается только обычный локальный EXE.")
    if os.name=="nt" and (str(p).startswith(("\\\\","//")) or p.drive.startswith("\\\\")):
        raise Invalid("Сетевые пути не поддерживаются.")
    try:
        resolved=p.resolve(strict=True)
        if not stat.S_ISREG(resolved.stat().st_mode) or resolved.suffix.lower()!=".exe": raise OSError()
    except OSError: raise Invalid("EXE не найден.") from None
    if os.name=="nt" and (str(resolved).startswith(("\\\\","//")) or not resolved.drive):
        raise Invalid("Нужен локальный диск.")
    return str(resolved)

class Library:
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS games (
             id TEXT PRIMARY KEY,title TEXT NOT NULL, exe TEXT UNIQUE,
             favorite INTEGER NOT NULL DEFAULT 0 CHECK(favorite IN (0,1)),
             created TEXT NOT NULL,last_launch TEXT)""")
            db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            columns={r[1] for r in db.execute("PRAGMA table_info(games)")}
            if "source" not in columns:db.execute("ALTER TABLE games ADD COLUMN source TEXT NOT NULL DEFAULT 'local'")
            if "external_id" not in columns:db.execute("ALTER TABLE games ADD COLUMN external_id TEXT")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS game_source_external ON games(source,external_id) WHERE external_id IS NOT NULL")
            db.execute("PRAGMA user_version=2")
    @contextmanager
    def connect(self):
        c=sqlite3.connect(self.path,timeout=10)
        c.row_factory=sqlite3.Row
        try:
            with c:yield c
        finally:c.close()
    def list(self):
        with self.connect() as db:
            result=[]
            for row in db.execute("SELECT * FROM games ORDER BY favorite DESC,title COLLATE NOCASE,id"):
                r=dict(row);r["favorite"]=bool(r["favorite"])
                try: r["available"]=bool(r["exe"] and validate_exe(r["exe"]))
                except Invalid:r["available"]=False
                r["launchable"]=r["available"] and os.name=="nt"
                r["license"]="unknown";r["clientRequirement"]="unknown"
                result.append(r)
            return result
    def add(self,title,selected_exe=None):
        title=validate_title(title)
        exe=validate_exe(selected_exe) if selected_exe else None
        id=uuid.uuid4().hex
        try:
            with self.connect() as db:db.execute("INSERT INTO games(id,title,exe,created) VALUES(?,?,?,?)",(id,title,exe,datetime.datetime.now(datetime.timezone.utc).isoformat()))
        except sqlite3.IntegrityError:raise Invalid("Этот EXE уже добавлен.") from None
        return id
    def import_steam(self,rows):return self.import_metadata("steam",rows)
    def import_epic(self,rows):return self.import_metadata("epic",rows)
    def import_metadata(self,source,rows):
        if source not in {"steam","epic"}:raise Invalid("Неизвестный источник.")
        # Only caller-approved parsed previews are passed by the server.
        if not isinstance(rows,list) or len(rows)>2000:raise Invalid("Некорректный импорт.")
        added=0;duplicates=0
        with self.connect() as db:
            for r in rows:
                appid=r.get("appid")
                if source=="steam":
                    valid=isinstance(appid,str) and appid.isascii() and appid.isdigit() and 1<=len(appid)<=10 and not appid.startswith("0")
                else:
                    from .epic_local import validate_appname
                    valid=validate_appname(appid)
                if not valid:raise Invalid("Некорректный идентификатор.")
                title=validate_title(r.get("title"))
                cursor=db.execute("INSERT INTO games(id,title,created,source,external_id) VALUES(?,?,?,?,?) ON CONFLICT(source,external_id) WHERE external_id IS NOT NULL DO NOTHING",
                    (uuid.uuid4().hex,title,datetime.datetime.now(datetime.timezone.utc).isoformat(),source,appid))
                added+=cursor.rowcount;duplicates+=1-cursor.rowcount
        return {"added":added,"duplicates":duplicates}
    def edit(self,id,title,favorite):
        title=validate_title(title)
        if type(favorite) is not bool:raise Invalid("Некорректное значение.")
        with self.connect() as db:
            if not db.execute("UPDATE games SET title=?,favorite=? WHERE id=?",(title,int(favorite),id)).rowcount:raise Invalid("Запись не найдена.")
    def remove(self,id):
        with self.connect() as db:
            if not db.execute("DELETE FROM games WHERE id=?",(id,)).rowcount:raise Invalid("Запись не найдена.")
    def setting(self,key,value=None):
        options={"started":{"yes","no"},"motion":{"off","soft","jelly"},"steamHandoff":{"yes","no"},"artwork":{"yes","no"},"starReminderDismissed":{"yes","no"}}
        if key not in options:raise Invalid("Неизвестная настройка.")
        with self.connect() as db:
            if value is not None:
                if value not in options[key]:raise Invalid("Некорректная настройка.")
                db.execute("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",(key,value))
            row=db.execute("SELECT value FROM settings WHERE key=?",(key,)).fetchone()
            return row[0] if row else ({"motion":"soft","artwork":"yes"}.get(key,"no"))
    def launch(self,id):
        if os.name!="nt": raise Invalid("Запуск игр проверяется только на Windows.")
        with self.connect() as db:
            row=db.execute("SELECT exe FROM games WHERE id=?",(id,)).fetchone()
            if not row or not row[0]:raise Invalid("У игры нет выбранного EXE.")
            p=Path(validate_exe(row[0]))
            if str(p)!=row[0]:raise Invalid("Путь изменился: добавьте игру повторно.")
            try: subprocess.Popen([str(p)],cwd=str(p.parent),shell=False)
            except OSError:raise Invalid("Система не смогла открыть EXE.") from None
            db.execute("UPDATE games SET last_launch=? WHERE id=?",(datetime.datetime.now(datetime.timezone.utc).isoformat(),id))
