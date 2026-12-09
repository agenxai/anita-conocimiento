import argparse,json
from .packages import load_package
from .storage import Store

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True)
    for name in ('validate','diff','publish'):
        c=sub.add_parser(name); c.add_argument('package')
    c=sub.add_parser('rollback'); c.add_argument('profile'); c.add_argument('release')
    sub.add_parser('list'); sub.add_parser('init')
    a=p.parse_args()
    if a.command=='validate':
        d=load_package(a.package); print(json.dumps({'hash':d['hash'],'profile':d['profile'],'units':len(d['units'])})); return
    s=Store(); s.init()
    if a.command=='init': return
    if a.command=='list':
        with s.db() as db: print(json.dumps(db.execute('SELECT id,profile,hash,collection FROM releases ORDER BY created_at').fetchall(),default=str,indent=2))
    elif a.command=='rollback': s.rollback(a.profile,a.release); print(a.release)
    else:
        d=load_package(a.package)
        if a.command=='publish': print(s.publish(d))
        else:
            old=s.active(d['profile']); previous={u['id']:u for u in old['data']['units']} if old else {}; current={u['id']:u for u in d['units']}
            print(json.dumps({'added':list(current.keys()-previous.keys()),'removed':list(previous.keys()-current.keys()),'changed':[k for k in current.keys()&previous.keys() if current[k]!=previous[k]],'hash':d['hash']},indent=2))
if __name__=='__main__': main()
