"""Portable MySQL backup with a private defaults file; never puts passwords in argv."""
import argparse,os,subprocess,tempfile,tarfile
from pathlib import Path
from datetime import datetime,timezone
from dotenv import dotenv_values
ROOT=Path(__file__).resolve().parent.parent

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);p.add_argument('--mysqldump',default='mysqldump');p.add_argument('--defaults-file',help='Protected MySQL client option file for a dedicated backup account.');a=p.parse_args()
    env=dotenv_values(ROOT/'.env');out=Path(a.output).resolve();out.mkdir(parents=True,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ');base=out/('phishguard-'+stamp)
    temp=None
    if a.defaults_file:options=str(Path(a.defaults_file).resolve())
    else:
        # Local default; production should pass a dedicated backup account file.
        fd,options=tempfile.mkstemp(prefix='pg-backup-',suffix='.cnf');temp=options
        def quote(value):return '"'+str(value).replace('\\','\\\\').replace('"','\\"').replace('\n','\\n')+'"'
        with os.fdopen(fd,'w') as f:
            f.write('[client]\n'+''.join(k+'='+quote(env[e])+'\n' for k,e in [('host','DB_HOST'),('port','DB_PORT'),('user','DB_USER'),('password','DB_PASSWORD')]))
    try:
        with base.with_suffix('.sql').open('xb') as f:
            os.chmod(f.name,0o600)
            subprocess.run([a.mysqldump,'--defaults-extra-file='+options,'--single-transaction','--no-tablespaces','--set-gtid-purged=OFF',env['DB_NAME']],stdout=f,check=True)
        with tarfile.open(base.with_suffix('.media.tar.gz'),'w:gz') as archive:
            if (ROOT/'private_media').exists():archive.add(ROOT/'private_media',arcname='private_media')
        os.chmod(base.with_suffix('.media.tar.gz'),0o600)
    except Exception:
        base.with_suffix('.sql').unlink(missing_ok=True);raise
    finally:
        if temp:os.unlink(temp)
    print('Backup created:',base.name+'.sql and .media.tar.gz')
    print('Store encrypted off-host. Protect .env and encryption keys separately. See docs/DEPLOYMENT.md for restore.')
if __name__=='__main__':main()
