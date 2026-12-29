"""Conservative Windows official-client handoff; no Steam credentials or private APIs."""
import base64
import os
import re
import stat
import subprocess
from pathlib import Path
from .core import Invalid, validate_exe

def launch_uri(appid):
    if not isinstance(appid,str) or not re.fullmatch(r"[1-9][0-9]{0,9}",appid) or int(appid)>4294967295:
        raise Invalid("Недопустимый Steam AppID.")
    return "steam://run/"+appid

def registered_handler(command):
    # Accept only a quoted steam.exe and a single URI placeholder, optional --.
    # Never execute the registry command string or accept any other arguments.
    if not isinstance(command,str) or len(command)>8192:
        raise Invalid("Неподдерживаемый обработчик Steam.")
    m=re.fullmatch(r'"([^"\r\n]+)"[ \t]+(?:(--)[ \t]+)?"%1"',command.strip())
    if not m:
        raise Invalid("Неподдерживаемый обработчик Steam.")
    return m.group(1),bool(m.group(2))

def build_argv(executable, separator, action, appid=None):
    if action=="run":
        return [executable]+(["--"] if separator else [])+[launch_uri(appid)]
    if action=="open" and appid is None:
        return [executable]
    if action=="tray" and appid is None:
        return [executable,"-silent"]
    raise Invalid("Недопустимое действие Steam.")

def read_registration():
    if os.name!="nt":
        raise Invalid("Steam handoff доступен только на Windows.")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r"Software\Valve\Steam",0,winreg.KEY_READ) as key:
        exe,kind=winreg.QueryValueEx(key,"SteamExe")
        if kind!=winreg.REG_SZ:raise Invalid("Недопустимая регистрация Steam.")
    with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,r"steam\shell\open\command",0,winreg.KEY_READ) as key:
        command,kind=winreg.QueryValueEx(key,None)
        if kind!=winreg.REG_SZ:raise Invalid("Недопустимая регистрация Steam.")
    return exe,command

def signed_valve(path:Path):
    # Windows trust via Authenticode. No downloaded scripts, no profile, no
    # user-controlled PowerShell interpolation; environment carries only path.
    root=os.getenv("SystemRoot")
    if not root:return False
    ps=Path(root)/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    if not ps.is_absolute() or not ps.is_file():return False
    script=("$ErrorActionPreference='Stop';"
            "$s=Get-AuthenticodeSignature -LiteralPath $env:MIORA_VERIFY_STEAM;"
            "if($s.Status -ne 'Valid' -or -not $s.SignerCertificate){exit 1};"
            "$n=$s.SignerCertificate.GetNameInfo([System.Security.Cryptography.X509Certificates.X509NameType]::SimpleName,$false);"
            "if($n -notin @('Valve Corp.','Valve Corporation')){exit 2};exit 0")
    encoded=base64.b64encode(script.encode("utf-16le")).decode("ascii")
    try:
        result=subprocess.run([str(ps),"-NoProfile","-NonInteractive","-EncodedCommand",encoded],
                              env={**os.environ,"MIORA_VERIFY_STEAM":str(path)},stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20,shell=False)
        return result.returncode==0
    except (OSError,subprocess.TimeoutExpired):return False

class SteamHandoff:
    def __init__(self, *, registration=read_registration, signature=signed_valve, spawn=subprocess.Popen, platform=None):
        self.registration=registration;self.signature=signature;self.spawn=spawn;self.platform=platform or os.name
    def transfer(self,action,appid=None):
        if self.platform!="nt":raise Invalid("Steam handoff доступен только на Windows.")
        # Check typed input prior to reading registry and before launching.
        build_argv("steam.exe",False,action,appid)
        try:
            registered,command=self.registration()
            handler,separator=registered_handler(command)
            exe=Path(validate_exe(registered));target=Path(validate_exe(handler))
            if exe.name.lower()!="steam.exe" or os.path.normcase(str(exe))!=os.path.normcase(str(target)):
                raise Invalid("Регистрация Steam не совпадает.")
            info=exe.lstat()
            if exe.is_symlink() or getattr(info,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0):
                raise Invalid("Недопустимый файл Steam.")
            if not self.signature(exe):raise Invalid("Подпись официального клиента не подтверждена.")
            # Authenticate file again if its identity changed during verification.
            after=exe.lstat()
            if (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):
                raise Invalid("Файл Steam изменился.")
            self.spawn(build_argv(str(exe),separator,action,appid),cwd=str(exe.parent),shell=False)
        except (OSError,ValueError,TypeError) as exc:
            if isinstance(exc,Invalid):raise
            raise Invalid("Официальный клиент Steam недоступен или не подтверждён.") from None
        return {"handoff":"requested","gameLaunchVerified":False,"accountVerified":False}
