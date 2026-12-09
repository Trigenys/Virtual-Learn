"""Read-only ST-07 lab catalogue of installed pack metadata, not authorization.

No new persistent table, engine dependency, trust refresh, or activation.
The v1 manifest cannot attest engine/ABI/scientific compatibility.
"""
import re
from dataclasses import dataclass
from local_cas import StorageError

MAX_PAGE = 50
IDENTITY = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}')

@dataclass(frozen=True)
class PackCandidate:
    pack_code: str
    version: str
    platform: str
    sequence: int
    manifest_sha256: str
    installation_state: str
    engine_compatibility: str = 'UNKNOWN'
    availability: str = 'UNVERIFIED'

@dataclass(frozen=True)
class Page:
    rows: tuple
    next_cursor: tuple | None

def _identity(value):
    return type(value) is str and IDENTITY.fullmatch(value) is not None

def list_candidates(db, platform, limit=MAX_PAGE, after=None):
    """Bounded keyset page within one platform, no BLOB asset/manifest loading.

    Cursor is (pack_code, sequence); separate calls are not a frozen snapshot.
    A verified/active database state is historical, not current trust, license
    or loader compatibility. Caller must perform actual checks before use.
    """
    if not _identity(platform) or type(limit) is not int or not 1 <= limit <= MAX_PAGE:
        raise StorageError('invalid catalogue bounds')
    params = [platform]
    where = 'm.platform=?'
    if after is not None:
        if (type(after) is not tuple or len(after) != 2 or not _identity(after[0])
            or type(after[1]) is not int or not 1 <= after[1] < 2**53):
            raise StorageError('invalid catalogue cursor')
        where += ' AND (m.pack_code,m.sequence)>(?,?)'
        params.extend(after)
    params.append(limit+1)
    rows = db.execute(
        'SELECT m.pack_code,r.version,m.platform,m.sequence,r.manifest_digest,i.state '
        'FROM pack_manifests m JOIN content_releases r USING(release_id) '
        'JOIN installed_packs i USING(release_id) WHERE '+where+
        ' ORDER BY m.pack_code,m.sequence LIMIT ?',params).fetchall()
    result = []
    for pack,version,target,sequence,digest,state in rows[:limit]:
        if (not _identity(pack) or not _identity(version) or target!=platform
            or type(sequence) is not int or not 1<=sequence<2**53
            or type(digest) is not bytes or len(digest)!=32
            or state not in ('verified','active','superseded')):
            raise StorageError('invalid catalogue metadata')
        result.append(PackCandidate(pack,version,target,sequence,digest.hex(),state))
    cursor = (result[-1].pack_code,result[-1].sequence) if len(rows)>limit else None
    return Page(tuple(result),cursor)
