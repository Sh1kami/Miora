"""Shared read-only local manifest directory scanner. No network or recursive walk."""
import os, stat
from pathlib import Path
from .core import Invalid
MAX_FILE=131072
MAX_ENTRIES=5000
MAX_GAMES=2000
def _regular(st):
    return stat.S_ISREG(st.st_mode) and not getattr(st,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)
def _reparse(st):
    return bool(getattr(st,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400))
def scan_directory(directory,filename_pattern,parser,*,sort_key):
    p=Path(directory)
    if not p.is_absolute() or p.is_symlink():raise Invalid("Выберите локальную папку манифестов.")
    if os.name=="nt" and str(p).startswith(("\\\\","//")):raise Invalid("Сетевые папки не поддерживаются.")
    try:
        st=p.lstat()
        if _reparse(st) or not stat.S_ISDIR(st.st_mode) or p.resolve(strict=True)!=p:raise Invalid("Выберите обычную папку манифестов.")
    except OSError:raise Invalid("Папка недоступна.") from None
    found=[];skipped=0;seen=0
    try:
        with os.scandir(p) as entries:
            for entry in entries:
                seen+=1
                if seen>MAX_ENTRIES:raise Invalid("Папка слишком большая; выберите папку манифестов напрямую.")
                m=filename_pattern.fullmatch(entry.name)
                if not m:continue
                if len(found)>=MAX_GAMES:raise Invalid("Слишком много игр в одной папке.")
                try:
                    # Windows DirEntry.stat omits the file identity used below.
                    # Fetch fresh, non-following metadata, then still compare
                    # the opened regular-file handle before reading.
                    s=os.stat(entry.path,follow_symlinks=False)
                    if not _regular(s) or s.st_size>MAX_FILE:raise Invalid("Небезопасный манифест.")
                    fd=os.open(entry.path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_BINARY",0))
                    try:
                        after=os.fstat(fd)
                        if not _regular(after) or (after.st_dev,after.st_ino)!=(s.st_dev,s.st_ino):raise Invalid("Файл изменился.")
                        with os.fdopen(fd,"rb",closefd=False) as f:raw=f.read(MAX_FILE+1)
                    finally:os.close(fd)
                    found.append(parser(raw,m.group(1)))
                except (OSError,Invalid):skipped+=1
    except OSError:raise Invalid("Папка недоступна.") from None
    found.sort(key=sort_key)
    return {"games":found,"skipped":skipped}
