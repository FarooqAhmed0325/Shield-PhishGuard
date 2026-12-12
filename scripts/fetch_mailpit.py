"""Fetch the pinned upstream Windows AMD64 Mailpit release and verify its SHA-256."""
import hashlib,io,os,sys,urllib.request,zipfile
from pathlib import Path
VERSION='v1.31.2'
SHA256='42c20e5c3254125ea7489847811f10d70e39de573fe41d03a61412c87913e995'
ROOT=Path(__file__).resolve().parent.parent
TARGET=ROOT/'tools'/'mailpit.exe'
def main():
    if TARGET.exists():print('tools/mailpit.exe exists; left unchanged.');return
    url=f'https://github.com/axllent/mailpit/releases/download/{VERSION}/mailpit-windows-amd64.zip'
    print(f'Downloading Mailpit {VERSION} from its official release...')
    with urllib.request.urlopen(url,timeout=60) as response:data=response.read(40*1024*1024)
    if hashlib.sha256(data).hexdigest()!=SHA256:raise SystemExit('Mailpit checksum mismatch. No executable was installed.')
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entry=next(x for x in archive.namelist() if Path(x).name=='mailpit.exe')
        executable=archive.read(entry)
    TARGET.parent.mkdir(exist_ok=True);TARGET.write_bytes(executable)
    print('Mailpit installed in tools/. It runs only when start_local.ps1 is used.')
if __name__=='__main__':main()
