"""Read-only, bounded Steam local appmanifest metadata preview.
No account files, tokens, network, file writes, license or launch claims.
"""
import os, re, stat
from pathlib import Path
from .core import Invalid, validate_title

_FILENAME = re.compile(r"appmanifest_([1-9][0-9]{0,9})\.acf",re.ASCII)
_TOKEN = re.compile(r'\s*(?://[^\r\n]*(?:\r?\n|$)|("(?:[^"\\\x00-\x1f]|\\["\\])*")|([{}]))')
_TRAILING = re.compile(r"\s*\Z")
MAX_FILE=131072
MAX_ENTRIES=5000
MAX_GAMES=2000

def _regular(st):
    return stat.S_ISREG(st.st_mode) and not getattr(st,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)
def _reparse(st):
    return bool(getattr(st,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400))
def parse_manifest(raw,expected):
    if not isinstance(raw,bytes) or len(raw)>MAX_FILE:raise Invalid("Слишком большой манифест.")
    try:text=raw.decode("utf-8-sig")
    except UnicodeError:raise Invalid("Неизвестная кодировка.") from None
    tokens=[];pos=0
    while pos<len(text):
        if _TRAILING.match(text,pos):break
        m=_TOKEN.match(text,pos)
        if not m:raise Invalid("Неподдерживаемый формат манифеста.")
        pos=m.end()
        if m.group(1) is not None:
            val=m.group(1)[1:-1].replace('\\\"','"').replace('\\\\','\\')
            tokens.append(("str",val))
        elif m.group(2):tokens.append(("brace",m.group(2)))
        if len(tokens)>16000:raise Invalid("Слишком сложный манифест.")
    i=0
    def read_object(depth):
        nonlocal i
        if depth>12 or i>=len(tokens) or tokens[i]!=("brace","{"):raise Invalid("Некорректный объект.")
        i+=1;result={}
        while i<len(tokens) and tokens[i]!=("brace","}"):
            kind,key=tokens[i];i+=1
            if kind!="str" or i>=len(tokens) or key.casefold() in result:raise Invalid("Некорректный ключ.")
            if tokens[i]==("brace","{"):value=read_object(depth+1)
            elif tokens[i][0]=="str":value=tokens[i][1];i+=1
            else:raise Invalid("Некорректное значение.")
            result[key.casefold()]=value
        if i>=len(tokens):raise Invalid("Незавершённый объект.")
        i+=1
        return result
    if not tokens or tokens[0][0]!="str" or tokens[0][1].casefold()!="appstate":raise Invalid("Нет AppState.")
    i=1;app=read_object(0)
    if i!=len(tokens) or app.get("appid")!=expected or not expected.isascii() or not expected.isdigit():raise Invalid("AppID не совпадает.")
    name=validate_title(app.get("name"))
    # StateFlags is just reported local metadata; never call it a license or verified install.
    flags=app.get("stateflags")
    state=flags if isinstance(flags,str) and flags.isascii() and flags.isdigit() and len(flags)<=10 else None
    return {"appid":expected,"title":name,"stateFlags":state,"license":"unknown","launchable":False}

def scan_manifest_directory(directory):
    p=Path(directory)
    if not p.is_absolute() or p.is_symlink():raise Invalid("Выберите локальную папку steamapps.")
    if os.name=="nt" and str(p).startswith(("\\\\","//")):raise Invalid("Сетевые папки не поддерживаются.")
    try:
        st=p.lstat()
        if _reparse(st) or not stat.S_ISDIR(st.st_mode) or p.resolve(strict=True)!=p:raise Invalid("Выберите обычную папку steamapps.")
    except OSError:raise Invalid("Папка недоступна.") from None
    found=[];skipped=0;seen=0
    try:
        with os.scandir(p) as entries:
            for entry in entries:
                seen+=1
                if seen>MAX_ENTRIES:raise Invalid("Папка слишком большая; выберите steamapps напрямую.")
                m=_FILENAME.fullmatch(entry.name)
                if not m:continue
                if len(found)>=MAX_GAMES:raise Invalid("Слишком много игр в одной папке.")
                try:
                    s=entry.stat(follow_symlinks=False)
                    if not _regular(s) or s.st_size>MAX_FILE:raise Invalid("Небезопасный манифест.")
                    fd=os.open(entry.path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0))
                    try:
                        after=os.fstat(fd)
                        if not _regular(after) or (after.st_dev,after.st_ino)!=(s.st_dev,s.st_ino):raise Invalid("Файл изменился.")
                        with os.fdopen(fd,"rb",closefd=False) as f:raw=f.read(MAX_FILE+1)
                    finally:os.close(fd)
                    found.append(parse_manifest(raw,m.group(1)))
                except (OSError,Invalid):skipped+=1
    except OSError:raise Invalid("Папка недоступна.") from None
    found.sort(key=lambda r:(r["title"].casefold(),int(r["appid"])))
    return {"games":found,"skipped":skipped}
