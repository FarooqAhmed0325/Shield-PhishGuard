"""Interactive local configuration. Does not overwrite secrets or alter existing users."""
import argparse,getpass,os,re,secrets,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent

def prompt(label,default):return input(f'{label} [{default}]: ').strip() or default

def main():
    from cryptography.fernet import Fernet
    import MySQLdb
    parser=argparse.ArgumentParser();parser.add_argument('--existing',action='store_true',help='Use databases and accounts already provisioned by a DBA.');args=parser.parse_args()
    target=ROOT/'.env'
    if target.exists():
        print('.env already exists and was left unchanged. Edit it directly if necessary.');return
    print('PhishGuard local configuration: MySQL 8.4 must already be running. Passwords are not echoed.')
    host=prompt('MySQL host','127.0.0.1');port=int(prompt('MySQL port','3306'))
    name=prompt('New database name','phishguard');user=prompt('New app account','phishguard_app')
    if not re.fullmatch(r'[a-z][a-z0-9_]{1,35}',name) or not re.fullmatch(r'[a-z][a-z0-9_]{1,25}',user):raise SystemExit('Use lowercase letters, digits and underscores for names.')
    test_name=name+'_test';test_user=user+'_test'
    password=getpass.getpass('App database password (blank generates one): ') or secrets.token_urlsafe(30)
    test_password=getpass.getpass('Test database password (blank generates one): ') or secrets.token_urlsafe(30)
    if not args.existing:
        if host not in ('127.0.0.1','localhost'):raise SystemExit('Automatic provisioning is local only. Use --existing for remote databases.')
        admin=prompt('MySQL administrator account','root');admin_password=getpass.getpass('MySQL administrator password: ')
        connection=MySQLdb.connect(host=host,port=port,user=admin,passwd=admin_password,charset='utf8mb4',autocommit=True)
        cursor=connection.cursor()
        # Refuse an existing schema/account, so a typo never overwrites an installation.
        for db in (name,test_name):
            cursor.execute('SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=%s',(db,))
            if cursor.fetchone():raise SystemExit(f'Database {db} already exists. Use --existing with its credentials or choose another name.')
        for account in (user,test_user):
            cursor.execute('SELECT User FROM mysql.user WHERE User=%s',(account,))
            if cursor.fetchone():raise SystemExit(f'Account {account} exists; choose another name or use --existing.')
        for db,account,pwd in ((name,user,password),(test_name,test_user,test_password)):
            cursor.execute(f'CREATE DATABASE `{db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci')
            cursor.execute('CREATE USER %s@%s IDENTIFIED BY %s',(account,'127.0.0.1',pwd))
            # Schema-specific DDL supports migrations, and the test account may recreate only its own schema.
            cursor.execute(f'GRANT ALL PRIVILEGES ON `{db}`.* TO %s@%s',(account,'127.0.0.1'))
        connection.close()
    for db,account,pwd in ((name,user,password),(test_name,test_user,test_password)):
        con=MySQLdb.connect(host=host,port=port,user=account,passwd=pwd,db=db);con.close()
    values={'DB_HOST':host,'DB_PORT':str(port),'DB_NAME':name,'DB_USER':user,'DB_PASSWORD':password,'DB_TEST_NAME':test_name,'DB_TEST_USER':test_user,'DB_TEST_PASSWORD':test_password,'DJANGO_SECRET_KEY':secrets.token_urlsafe(64),'ENCRYPTION_KEY':Fernet.generate_key().decode()}
    content=(ROOT/'.env.example').read_text()
    def quoted(value):return "'"+str(value).replace('\\','\\\\').replace("'","\\'")+"'"
    content='\n'.join(key+'='+quoted(values[key]) if (key:=line.split('=',1)[0]) in values else line for line in content.splitlines())+'\n'
    fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    with os.fdopen(fd,'w') as file:file.write(content)
    print('Created .env with random application secrets. Keep it private and back it up securely.')
if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('\nCancelled.');sys.exit(1)
    except Exception as exc:print(f'Configuration failed ({type(exc).__name__}): {exc}');sys.exit(1)
