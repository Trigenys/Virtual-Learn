"""Experimental pack install/activation; trust adapter must be supplied externally."""
import hashlib
import json
import re
import uuid
from local_cas import StorageError, hash_name
from exchange_spike import transaction, decode


def uid(): return uuid.uuid4().bytes

def digest(raw): return hashlib.sha256(raw).digest()

def check(ok, why):
    if not ok: raise StorageError(why)

def one(db, sql, args=()): return db.execute(sql,args).fetchone()

def manifest(raw, platform):
    check(type(raw) is bytes and 0<len(raw)<=262144,'manifest bounds')
    try: m=decode(raw)
    except ValueError as e: raise StorageError('invalid manifest JSON') from e
    check(type(m) is dict and set(m)=={'v','pack','version','platform','sequence','assets','dependencies'},'manifest fields')
    check(type(m['v']) is int and m['v']==1,'manifest version')
    for k in ('pack','version','platform'):
        check(type(m[k]) is str and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}',m[k]),'manifest identity')
    check(m['platform']==platform and type(m['sequence']) is int and 1<=m['sequence']<2**53,'platform/sequence')
    check(type(m['assets']) is list and 0<len(m['assets'])<=1000 and type(m['dependencies']) is list and len(m['dependencies'])<=64,'manifest counts')
    seen=set(); total=0
    for a in m['assets']:
        check(type(a) is dict and set(a)=={'sha256','size','media_type','purpose'},'descriptor fields')
        hash_name(a['sha256']); check(type(a['size']) is int and 0<a['size']<=64*1024*1024,'asset bounds')
        check(a['media_type'] in ('model/gltf-binary','image/ktx2','application/json','image/png','audio/ogg','application/octet-stream'),'media type')
        check(type(a['purpose']) is str and re.fullmatch('[a-z][a-z0-9._-]{0,127}',a['purpose']),'purpose')
        k=(a['sha256'],a['purpose']);check(k not in seen,'duplicate descriptor');seen.add(k);total+=a['size']
    check(total<=512*1024*1024,'pack size limit')
    for d in m['dependencies']: hash_name(d)
    check(len(set(m['dependencies']))==len(m['dependencies']),'duplicate dependency')
    return m

class Packs:
    def __init__(self, db, cas, platform, verify_target, *, verify_asset=None):
        check(callable(verify_target),'trusted target verifier required')
        self.db,self.cas,self.platform,self.verify_target=db,cas,platform,verify_target
        check(verify_asset is None or callable(verify_asset),'invalid asset verifier')
        self.verify_asset=verify_asset

    def closure(self, m):
        """Resolve exact already installed manifests, reject conflicting pack versions."""
        found={}; by_pack={m['pack']:None}; pending=list(m['dependencies'])
        while pending:
            h=pending.pop()
            if h in found: continue
            check(len(found)<256,'dependency closure limit')
            row=one(self.db,'SELECT r.release_id,p.exact_manifest FROM content_releases r JOIN pack_manifests p USING(release_id) JOIN installed_packs i USING(release_id) WHERE r.manifest_digest=?',(bytes.fromhex(h),))
            check(row is not None and digest(row[1]).hex()==h and self.verify_target(row[1]) is True,'missing, corrupt or untrusted dependency')
            dep=manifest(row[1],self.platform)
            check(dep['pack'] not in by_pack,'dependency conflict or cycle')
            by_pack[dep['pack']]=h;found[h]=(row[0],dep);pending.extend(dep['dependencies'])
        return found

    def verify_files(self, m):
        for a in m['assets']:
            path=self.cas.verify(a['sha256'],a['size'])
            if self.verify_asset is not None: self.verify_asset(a,path)

    def stage(self, raw, now, fail=lambda:None):
        # Adapter verifies exact target bytes against separately provisioned trust.
        check(type(raw) is bytes and 0<len(raw)<=262144,'manifest bounds')
        check(self.verify_target(raw) is True,'untrusted target')
        m=manifest(raw,self.platform); h=digest(raw); closure=self.closure(m)
        self.verify_files(m)
        for _,dep in closure.values(): self.verify_files(dep)
        with transaction(self.db):
            old=one(self.db,'SELECT release_id FROM content_releases WHERE manifest_digest=?',(h,))
            if old:
                check(one(self.db,'SELECT exact_manifest FROM pack_manifests JOIN installed_packs USING(release_id) WHERE release_id=?',old)==(raw,),'incomplete existing pack')
                return old[0]
            r=uid(); closure_hash=digest(json.dumps(sorted(closure),separators=(',',':')).encode())
            self.db.execute("INSERT INTO content_releases VALUES(?,?,?,?,?,1,'verified')",(r,m['pack'],m['version'],h,closure_hash))
            self.db.execute('INSERT INTO pack_manifests VALUES(?,?,?,?,?)',(r,m['pack'],m['platform'],m['sequence'],raw))
            for a in m['assets']:
                key=bytes.fromhex(a['sha256']);self.db.execute('INSERT INTO asset_objects VALUES(?,?,?) ON CONFLICT(sha256) DO NOTHING',(key,a['size'],now))
                check(one(self.db,'SELECT byte_size FROM asset_objects WHERE sha256=?',(key,))==(a['size'],),'asset registry conflict')
                self.db.execute('INSERT INTO pack_asset_references VALUES(?,?,?)',(r,key,a['purpose']))
            for h in m['dependencies']: self.db.execute('INSERT INTO pack_dependencies VALUES(?,?)',(r,closure[h][0]))
            self.db.execute("INSERT INTO installed_packs VALUES(?,?,?,?,'verified',NULL)",(uid(),r,m['pack'],m['platform']))
            self.db.execute("INSERT INTO installation_operations VALUES(?,?,'verified',?)",(uid(),r,now));fail()
        return r

    def activate(self, release_id, now, fail=lambda:None):
        row=one(self.db,'SELECT p.exact_manifest,r.manifest_digest,i.state FROM pack_manifests p JOIN content_releases r USING(release_id) JOIN installed_packs i USING(release_id) WHERE release_id=?',(release_id,))
        check(row is not None and digest(row[0])==row[1] and self.verify_target(row[0]) is True,'untrusted release')
        m=manifest(row[0],self.platform);self.verify_files(m)
        for _,dep in self.closure(m).values(): self.verify_files(dep)
        with transaction(self.db):
            if row[2]=='active': return
            check(row[2]=='verified','not activatable')
            self.db.execute("UPDATE installed_packs SET state='superseded' WHERE pack_code=? AND platform=? AND state='active'",(m['pack'],self.platform))
            self.db.execute("UPDATE installed_packs SET state='active',activated_at=? WHERE release_id=? AND state='verified'",(now,release_id))
            self.db.execute("INSERT INTO installation_operations VALUES(?,?,'activated',?)",(uid(),release_id,now));fail()
