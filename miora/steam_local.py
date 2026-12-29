"""Read-only, bounded Steam local appmanifest metadata preview.
No account files, tokens, network, file writes, license or launch claims.
"""
import re
from .manifest_scan import scan_directory,MAX_FILE
from .core import Invalid, validate_title

_FILENAME = re.compile(r"appmanifest_([1-9][0-9]{0,9})\.acf",re.ASCII)
_TOKEN = re.compile(r'\s*(?://[^\r\n]*(?:\r?\n|$)|("(?:[^"\\\x00-\x1f]|\\["\\])*")|([{}]))')
_TRAILING = re.compile(r"\s*\Z")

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
    return scan_directory(directory,_FILENAME,parse_manifest,
                          sort_key=lambda r:(r["title"].casefold(),int(r["appid"])))
