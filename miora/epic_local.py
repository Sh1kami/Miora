"""Conservative local Epic Launcher .item metadata; no credential/access files."""
import json,re
from .core import Invalid,validate_title
from .manifest_scan import scan_directory,MAX_FILE
_FILENAME=re.compile(r"([A-Za-z0-9_-]{1,128})\.item",re.ASCII|re.IGNORECASE)
_APPNAME=re.compile(r"[A-Za-z0-9_.-]{1,128}",re.ASCII)

def validate_appname(value):
    return isinstance(value,str) and bool(_APPNAME.fullmatch(value)) and value not in {".",".."}

def _object(pairs):
    result={};seen=set()
    for key,value in pairs:
        folded=key.casefold()
        if folded in seen:raise Invalid("Повторный ключ.")
        seen.add(folded);result[key]=value
    return result

def _depth(value,depth=0):
    if depth>12:raise Invalid("Слишком сложный JSON.")
    if isinstance(value,dict):
        for v in value.values():_depth(v,depth+1)
    if isinstance(value,list):
        for v in value:_depth(v,depth+1)

def parse_manifest(raw,_filename):
    if not isinstance(raw,bytes) or len(raw)>MAX_FILE:raise Invalid("Слишком большой манифест.")
    try:
        obj=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_object,
                       parse_constant=lambda _: (_ for _ in ()).throw(Invalid("Некорректное число.")))
        _depth(obj)
    except (UnicodeError,ValueError,RecursionError):raise Invalid("Некорректный или неподдерживаемый JSON.") from None
    if not isinstance(obj,dict) or not validate_appname(obj.get("AppName")):raise Invalid("Нет корректного AppName.")
    name=validate_title(obj.get("DisplayName"))
    # Only these two documented-by-consumer fields are ever returned or persisted.
    return {"appid":obj["AppName"],"title":name,"license":"unknown","launchable":False}

def scan_manifest_directory(directory):
    result=scan_directory(directory,_FILENAME,parse_manifest,
                          sort_key=lambda r:(r["title"].casefold(),r["appid"]))
    games={};conflicts=set()
    for row in result["games"]:
        appid=row["appid"]
        if appid in games:
            result["skipped"]+=1
            if games[appid]["title"]!=row["title"]:conflicts.add(appid)
        else:games[appid]=row
    for appid in conflicts:
        result["skipped"]+=1;del games[appid]
    result["games"]=list(games.values())
    return result
