"""Portable library backup without executable paths, account data or credentials."""
import hashlib,json,re,uuid,datetime
from .core import Invalid,validate_title
from .epic_local import validate_appname
FORMAT="miora-library"
VERSION=1
MAX_BYTES=1048576
MAX_RECORDS=5000
_LOCAL_ID=re.compile(r"[0-9a-f]{32}",re.ASCII)
_HASH=re.compile(r"[0-9a-f]{64}",re.ASCII)

def _canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")

def _digest(payload):return hashlib.sha256(_canonical(payload)).hexdigest()

def _object(pairs):
    result={}
    for k,v in pairs:
        if k in result:raise Invalid("Повторный ключ.")
        result[k]=v
    return result

def _validate_row(row):
    if not isinstance(row,dict):raise Invalid("Некорректная запись.")
    source=row.get("source")
    if source not in {"local","steam","epic"}:raise Invalid("Неизвестный источник.")
    field="recordId" if source=="local" else "externalId"
    if set(row)!={"source",field,"title","favorite"} or type(row["favorite"]) is not bool:raise Invalid("Неизвестные поля или данные.")
    ident=row[field]
    if source=="local":valid=isinstance(ident,str) and bool(_LOCAL_ID.fullmatch(ident))
    elif source=="steam":valid=isinstance(ident,str) and ident.isascii() and ident.isdigit() and 1<=len(ident)<=10 and not ident.startswith("0")
    else:valid=validate_appname(ident)
    if not valid:raise Invalid("Некорректный идентификатор.")
    title=validate_title(row["title"])
    if title!=row["title"]:raise Invalid("Неканоническое имя.")
    return (source,ident)

def _validate_rows(rows):
    if not isinstance(rows,list) or len(rows)>MAX_RECORDS:raise Invalid("Слишком много записей.")
    ids=set()
    for row in rows:
        key=_validate_row(row)
        if key in ids:raise Invalid("Повторная запись в копии.")
        ids.add(key)
    return rows

def encode_backup(rows):
    _validate_rows(rows)
    payload={"format":FORMAT,"version":VERSION,"records":rows}
    result={**payload,"sha256":_digest(payload)}
    raw=_canonical(result)
    if len(raw)>MAX_BYTES:raise Invalid("Копия слишком велика.")
    return raw

def decode_backup(text):
    if not isinstance(text,str) or len(text)>MAX_BYTES:raise Invalid("Некорректный размер копии.")
    try:
        if len(text.encode("utf-8"))>MAX_BYTES:raise Invalid("Копия слишком велика.")
        obj=json.loads(text,object_pairs_hook=_object,
                       parse_constant=lambda _:(_ for _ in ()).throw(Invalid("Некорректное число.")))
        if not isinstance(obj,dict) or set(obj)!={"format","version","records","sha256"} or obj["format"]!=FORMAT or type(obj["version"]) is not int or obj["version"]!=VERSION:
            raise Invalid("Неизвестный формат или версия.")
        if not isinstance(obj["sha256"],str) or not _HASH.fullmatch(obj["sha256"]):raise Invalid("Некорректная контрольная сумма.")
        rows=_validate_rows(obj["records"])
        payload={k:obj[k] for k in ("format","version","records")}
        if obj["sha256"]!=_digest(payload):raise Invalid("Повреждённая копия.")
        return rows
    except (ValueError,TypeError,UnicodeError,RecursionError):raise Invalid("Некорректная или повреждённая копия.") from None

def export_library(library):
    # Read only the portable fields. Do not read executable paths or timestamps.
    with library.connect() as db:
        rows=[]
        for record in db.execute("SELECT id,title,favorite,source,external_id FROM games ORDER BY source,id LIMIT ?",(MAX_RECORDS+1,)):
            if record["source"]=="local":identity={"recordId":record["id"]}
            else:identity={"externalId":record["external_id"]}
            rows.append({"source":record["source"],**identity,"title":record["title"],"favorite":bool(record["favorite"])})
    return encode_backup(rows)

def _exists(db,source,ident):
    if source=="local":
        row=db.execute("SELECT source FROM games WHERE id=?",(ident,)).fetchone()
        if row and row["source"]!="local":raise Invalid("Конфликт локального идентификатора.")
        return bool(row)
    return bool(db.execute("SELECT 1 FROM games WHERE source=? AND external_id=?",(source,ident)).fetchone())

def preview_library(library,rows):
    _validate_rows(rows)
    added=0;duplicates=0
    with library.connect() as db:
        for row in rows:
            source,ident=_validate_row(row)
            if _exists(db,source,ident):duplicates+=1
            else:added+=1
    return {"total":len(rows),"new":added,"existing":duplicates,
            "sample":[{"title":r["title"],"source":r["source"]} for r in rows[:20]]}

def import_library(library,rows):
    _validate_rows(rows)
    added=0;duplicates=0
    with library.connect() as db:
        # Recheck uniqueness within a write transaction, not merely at preview.
        db.execute("BEGIN IMMEDIATE")
        for row in rows:
            source,ident=_validate_row(row)
            if _exists(db,source,ident):duplicates+=1;continue
            record_id=ident if source=="local" else uuid.uuid4().hex
            db.execute("INSERT INTO games(id,title,favorite,created,source,external_id) VALUES(?,?,?,?,?,?)",
                       (record_id,row["title"],int(row["favorite"]),datetime.datetime.now(datetime.timezone.utc).isoformat(),
                        source,None if source=="local" else ident))
            added+=1
    return {"added":added,"duplicates":duplicates}
