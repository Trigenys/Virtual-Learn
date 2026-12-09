//! Trusted internal file admission. No paths or SQL are exported through the C ABI.
use std::{ffi::CStr, fs, path::{Path, PathBuf, Component}};
use rusqlite::{Connection, OpenFlags};
use libsqlite3_sys as sys;

#[derive(Debug)]
pub(crate) enum AdmissionError {
    Native, Path, Identity, Configuration, Schema, Sql(rusqlite::Error),
}
impl From<rusqlite::Error> for AdmissionError {
    fn from(e: rusqlite::Error) -> Self { Self::Sql(e) }
}
type Result<T> = std::result::Result<T, AdmissionError>;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) enum Role { Reader, Writer }
#[derive(Clone, Copy, Debug)]
pub(crate) enum Journal { Wal, Delete }
impl Journal {
    fn name(self) -> &'static str { match self { Self::Wal=>"wal", Self::Delete=>"delete" } }
    // FULL is durable in WAL under SQLite's VFS assumptions; DELETE needs
    // EXTRA to sync the directory after unlinking the rollback journal.
    pub(crate) fn synchronous(self)->i64 { match self { Self::Wal=>2, Self::Delete=>3 } }
}
#[derive(Clone)]
pub(crate) struct Installation {
    pub root: PathBuf,
    pub relative: PathBuf,
    pub application_id: i32,
    pub version: i32,
    pub journal: Journal,
}
impl Installation {
    pub(crate) fn path(&self) -> Result<PathBuf> {
        if !self.root.is_absolute() || self.relative.as_os_str().is_empty()
            || !self.relative.components().all(|c| matches!(c, Component::Normal(_))) {
            return Err(AdmissionError::Path);
        }
        let path = self.root.join(&self.relative);
        for p in path.ancestors() {
            if p.as_os_str().is_empty() { continue; }
            let m = fs::symlink_metadata(p).map_err(|_| AdmissionError::Path)?;
            if m.file_type().is_symlink() { return Err(AdmissionError::Path); }
            #[cfg(windows)] {
                use std::os::windows::fs::MetadataExt;
                if m.file_attributes() & 0x400 != 0 { return Err(AdmissionError::Path); }
            }
        }
        let canon = fs::canonicalize(&path).map_err(|_| AdmissionError::Path)?;
        let root = fs::canonicalize(&self.root).map_err(|_| AdmissionError::Path)?;
        if !canon.starts_with(root) || !path.is_file() { return Err(AdmissionError::Path); }
        Ok(path)
    }
}

type History = Vec<(i64, String)>;
type Schema = Vec<(String, String, String, Option<String>)>;

/// Evidence from an independently trusted, fully migrated reference, not the candidate.
#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct Evidence { history: History, schema: Schema }
impl Evidence {
    pub(crate) fn read(db: &Connection) -> Result<Self> {
        let mut stmt = db.prepare("SELECT version,checksum FROM schema_migrations ORDER BY version")?;
        let history: History = stmt.query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?.collect::<rusqlite::Result<_>>()?;
        let mut stmt = db.prepare("SELECT type,name,tbl_name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name")?;
        let schema: Schema = stmt.query_map([], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)))?.collect::<rusqlite::Result<_>>()?;
        if history.is_empty() || schema.is_empty() || history.iter().any(|(v,s)| *v<=0 || s.len()!=64 || !s.bytes().all(|b| b.is_ascii_hexdigit())) {
            return Err(AdmissionError::Schema);
        }
        Ok(Self { history, schema })
    }
}

/// SQLite callback. No Rust allocation, no unwind, no user context.
unsafe extern "C" fn authorize(
    _: *mut std::ffi::c_void, action: i32,
    first: *const std::ffi::c_char, second: *const std::ffi::c_char,
    _: *const std::ffi::c_char, _: *const std::ffi::c_char,
) -> i32 {
    // SAFETY: SQLite callback arguments are nullable NUL-terminated strings valid for this call.
    let a = if first.is_null() { &[][..] } else { unsafe { CStr::from_ptr(first) }.to_bytes() };
    let b = if second.is_null() { &[][..] } else { unsafe { CStr::from_ptr(second) }.to_bytes() };
    let allowed = match action {
        sys::SQLITE_ATTACH | sys::SQLITE_DETACH |
        sys::SQLITE_CREATE_INDEX | sys::SQLITE_CREATE_TABLE | sys::SQLITE_CREATE_TEMP_INDEX |
        sys::SQLITE_CREATE_TEMP_TABLE | sys::SQLITE_CREATE_TEMP_TRIGGER | sys::SQLITE_CREATE_TEMP_VIEW |
        sys::SQLITE_CREATE_TRIGGER | sys::SQLITE_CREATE_VIEW | sys::SQLITE_CREATE_VTABLE |
        sys::SQLITE_DROP_INDEX | sys::SQLITE_DROP_TABLE | sys::SQLITE_DROP_TEMP_INDEX |
        sys::SQLITE_DROP_TEMP_TABLE | sys::SQLITE_DROP_TEMP_TRIGGER | sys::SQLITE_DROP_TEMP_VIEW |
        sys::SQLITE_DROP_TRIGGER | sys::SQLITE_DROP_VIEW | sys::SQLITE_DROP_VTABLE |
        sys::SQLITE_ALTER_TABLE | sys::SQLITE_REINDEX | sys::SQLITE_ANALYZE => false,
        sys::SQLITE_PRAGMA => second.is_null() && [
            "foreign_keys","recursive_triggers","trusted_schema","busy_timeout","synchronous",
            "cache_size","query_only","journal_mode","application_id","user_version"
        ].iter().any(|n| a.eq_ignore_ascii_case(n.as_bytes())),
        sys::SQLITE_FUNCTION => !b.eq_ignore_ascii_case(b"load_extension"),
        sys::SQLITE_INSERT | sys::SQLITE_UPDATE | sys::SQLITE_DELETE => ![
            "schema_migrations","sqlite_master","sqlite_schema","sqlite_temp_master","sqlite_temp_schema"
        ].iter().any(|n| a.eq_ignore_ascii_case(n.as_bytes())),
        _ => true,
    };
    if allowed { sys::SQLITE_OK } else { sys::SQLITE_DENY }
}

#[derive(Clone)]
pub(crate) struct Factory { pub(crate) installation: Installation, pub(crate) approved: Evidence }
impl Factory {
    pub(crate) fn open(&self, role: Role) -> Result<Connection> {
        crate::verify_native().map_err(|_| AdmissionError::Native)?;
        let inst = &self.installation;
        if inst.application_id<=0 || inst.version<=0 ||
            self.approved.history.last().map(|r| r.0)!=Some(i64::from(inst.version)) {
            return Err(AdmissionError::Identity);
        }
        let path = inst.path()?;
        let flags = match role { Role::Reader=>OpenFlags::SQLITE_OPEN_READ_ONLY, Role::Writer=>OpenFlags::SQLITE_OPEN_READ_WRITE }
            | OpenFlags::SQLITE_OPEN_PRIVATE_CACHE | OpenFlags::from_bits_retain(sys::SQLITE_OPEN_NOFOLLOW);
        let db = Connection::open_with_flags(path, flags)?;
        // SQLite can silently fall back from read-write to read-only: check the effective mode.
        let readonly = unsafe { sys::sqlite3_db_readonly(db.handle(), c"main".as_ptr()) };
        if readonly != i32::from(role==Role::Reader) { return Err(AdmissionError::Configuration); }
        for (flag,value) in [(1010,true),(1017,false),(1005,false),(1002,true)] {
            crate::configure(&db,flag,value).map_err(|_| AdmissionError::Configuration)?;
        }
        let settings = [
            ("foreign_keys",1),("recursive_triggers",1),("trusted_schema",0),
            ("busy_timeout",3000),("synchronous",inst.journal.synchronous()),("cache_size",-8192),
            ("query_only",i64::from(role==Role::Reader)),
        ];
        for (name,value) in settings {
            db.pragma_update(None,name,value)?;
            if db.pragma_query_value(None,name,|r| r.get::<_,i64>(0))? != value {
                return Err(AdmissionError::Configuration);
            }
        }
        // Journal mode is read, never silently switched.
        if db.pragma_query_value(None,"journal_mode",|r|r.get::<_,String>(0))?!=inst.journal.name() {
            return Err(AdmissionError::Configuration);
        }
        if db.pragma_query_value(None,"application_id",|r|r.get::<_,i32>(0))?!=inst.application_id ||
            db.pragma_query_value(None,"user_version",|r|r.get::<_,i32>(0))?!=inst.version {
            return Err(AdmissionError::Identity);
        }
        db.execute_batch("BEGIN")?;
        let actual=Evidence::read(&db);
        db.execute_batch("ROLLBACK")?;
        if actual?!=self.approved { return Err(AdmissionError::Schema); }
        if !db.is_autocommit() { return Err(AdmissionError::Configuration); }
        let rc=unsafe { sys::sqlite3_set_authorizer(db.handle(),Some(authorize),std::ptr::null_mut()) };
        if rc!=sys::SQLITE_OK { return Err(AdmissionError::Configuration); }
        Ok(db)
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU64,Ordering};
    static NEXT:AtomicU64=AtomicU64::new(0);
    pub(crate) struct Fixture { pub(crate) root:PathBuf }
    impl Fixture {
        pub(crate) fn new() -> Self {
            let root=std::env::temp_dir().join(format!("vl-native-{}-{}",std::process::id(),NEXT.fetch_add(1,Ordering::Relaxed)));
            fs::create_dir(&root).unwrap();
            Self{root:fs::canonicalize(root).unwrap()}
        }
        pub(crate) fn factory(&self, journal: Journal)->Factory {
            let db=Connection::open(self.root.join("db.sqlite")).unwrap();
            db.execute_batch("PRAGMA application_id=123; PRAGMA user_version=1; CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, checksum TEXT NOT NULL); CREATE TABLE items(id INTEGER PRIMARY KEY, payload BLOB) STRICT; INSERT INTO schema_migrations VALUES(1,'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa');").unwrap();
            db.pragma_update(None,"journal_mode",journal.name()).unwrap();
            let approved=Evidence::read(&db).unwrap();
            drop(db);
            Factory{installation:Installation{root:self.root.clone(),relative:"db.sqlite".into(),application_id:123,version:1,journal},approved}
        }
    }
    impl Drop for Fixture { fn drop(&mut self){fs::remove_dir_all(&self.root).expect("fixture handles closed");} }
    #[test] fn roles_and_journal() {
        for journal in [Journal::Wal,Journal::Delete] {
            let f=Fixture::new(); let factory=f.factory(journal);
            let db=factory.open(Role::Writer).unwrap();
            assert_eq!(db.pragma_query_value(None,"synchronous",|r|r.get::<_,i64>(0)).unwrap(),journal.synchronous());
            assert!(db.execute_batch("PRAGMA synchronous=OFF").is_err());
            db.execute("INSERT INTO items VALUES(1,zeroblob(16))",[]).unwrap();
            drop(db);
            let db=factory.open(Role::Reader).unwrap();
            assert_eq!(db.pragma_query_value(None,"synchronous",|r|r.get::<_,i64>(0)).unwrap(),journal.synchronous());
            assert_eq!(db.query_row("SELECT count(*) FROM items",[],|r|r.get::<_,i64>(0)).unwrap(),1);
            assert!(db.execute("DELETE FROM items",[]).is_err());
        }
    }
    #[test] fn fail_closed() {
        let f=Fixture::new();let mut factory=f.factory(Journal::Wal);
        factory.installation.relative="missing.db".into();
        assert!(factory.open(Role::Writer).is_err());assert!(!f.root.join("missing.db").exists());
        factory.installation.relative="../outside.db".into();
        assert!(factory.open(Role::Writer).is_err());
        factory.installation.relative="db.sqlite".into();
        factory.installation.application_id=124;
        assert!(factory.open(Role::Writer).is_err());
        factory.installation.application_id=123;
        factory.installation.journal=Journal::Delete;
        assert!(factory.open(Role::Writer).is_err());
    }
    #[test] fn reject_drift_and_mutation() {
        let f=Fixture::new();let factory=f.factory(Journal::Delete);
        let db=factory.open(Role::Writer).unwrap();
        for sql in ["DROP TABLE items","UPDATE schema_migrations SET checksum='x'","PRAGMA foreign_keys=OFF","ATTACH ':memory:' AS evil","SELECT load_extension('evil')"] {
            assert!(db.execute_batch(sql).is_err(),"{sql}");
        }
        drop(db);
        let db=Connection::open(f.root.join("db.sqlite")).unwrap();
        db.execute_batch("CREATE TABLE drift(x);").unwrap();drop(db);
        assert!(factory.open(Role::Reader).is_err());
    }
    #[test] fn reject_history_drift() {
        let f=Fixture::new();let factory=f.factory(Journal::Delete);
        let db=Connection::open(f.root.join("db.sqlite")).unwrap();
        db.execute("UPDATE schema_migrations SET checksum=?1",["b".repeat(64)]).unwrap();drop(db);
        assert!(factory.open(Role::Reader).is_err());
    }
}

#[cfg(test)]
mod db06_integration {
    use super::*;
    use crate::runtime::{Runtime,Owner,RuntimeError};
    use std::time::Duration;
    fn exercise(profile:u8,journal:Journal) {
        let root=PathBuf::from(std::env::var_os("VL_DB06_FIXTURES").expect("explicit generated fixture root required"))
            .join(format!("{}-{}",char::from(profile),journal.name()));
        let reference=Connection::open_with_flags(root.join("reference.sqlite"),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        let approved=Evidence::read(&reference).unwrap();
        drop(reference);
        let factory=Factory{installation:Installation{root,relative:"candidate.sqlite".into(),
            application_id:i32::from_be_bytes([b'V',b'L',0,profile]),version:9,journal},approved};
        let wait=Duration::from_secs(10);
        let mut runtime=Runtime::new(factory.clone(),2,65536,wait,1,wait).unwrap();
        assert!(matches!(Owner::acquire(&factory.installation.root),Err(RuntimeError::Busy)));
        // Port the existing DC02 Python oracle to the native driver, not a second schema.
        // View identifiers originate solely from independently generated approved evidence.
        let views:Vec<String>=factory.approved.schema.iter()
            .filter(|(kind,_,_,_)|kind=="view").map(|(_,name,_,_)|name.clone()).collect();
        assert!(!views.is_empty(),"expected actual DB06 views");
        let settings:String=runtime.read(|db|db.query_row(
            "SELECT settings FROM policy_versions WHERE policy_id=?1 AND version=1",
            [&[b'p';16][..]],|r|r.get(0))).unwrap();
        assert_eq!(settings,"{}","v1 data preserved through migration");
        fn expect_constraint(result:rusqlite::Result<usize>,expected:i32){
            match result {
                Err(rusqlite::Error::SqliteFailure(code,_))=>assert_eq!(code.extended_code,expected),
                other=>panic!("expected extended SQLite constraint {expected}, got {other:?}"),
            }
        }
        let ticket=runtime.submit(256,|db|{
            use rusqlite::params;
            let tx=rusqlite::Transaction::new_unchecked(db,rusqlite::TransactionBehavior::Immediate)?;
            let policy=[b'q';16];
            let asset=[0xabu8;32];
            assert_eq!(tx.execute("INSERT INTO policy_versions VALUES (?1,1,'fixture',?2,?3,?4,1)",
                params![&policy[..],&[b's';16][..],r#"{"value":1}"#,&[b'd';32][..]])?,1);
            assert_eq!(tx.execute("INSERT INTO asset_objects VALUES(?1,12,1)",[&asset[..]])?,1);
            expect_constraint(tx.execute("INSERT INTO policy_versions VALUES (?1,1,'fixture',?2,?3,?4,1)",
                params![&[b'z';16][..],&[b's';16][..],"invalid JSON",&[b'd';32][..]]),
                sys::SQLITE_CONSTRAINT_CHECK);
            expect_constraint(tx.execute("UPDATE asset_objects SET byte_size=13 WHERE sha256=?1",[&asset[..]]),
                sys::SQLITE_CONSTRAINT_TRIGGER);
            expect_constraint(tx.execute("UPDATE policy_versions SET settings='{}' WHERE policy_id=?1 AND version=1",[&policy[..]]),
                sys::SQLITE_CONSTRAINT_TRIGGER);
            expect_constraint(tx.execute("DELETE FROM policy_versions WHERE policy_id=?1 AND version=1",[&policy[..]]),
                sys::SQLITE_CONSTRAINT_TRIGGER);
            expect_constraint(tx.execute("INSERT INTO pack_asset_references VALUES (?1,?2,'fixture')",
                params![&[b'r';16][..],&asset[..]]),sys::SQLITE_CONSTRAINT_FOREIGNKEY);
            tx.commit()?;
            Ok(1)
        }).unwrap();
        assert_eq!(ticket.wait(wait),Ok(1));
        runtime.read(|db|{
            assert_eq!(db.query_row("SELECT settings FROM policy_versions WHERE policy_id=?1 AND version=1",
                [&[b'q';16][..]],|r|r.get::<_,String>(0))?,r#"{"value":1}"#);
            assert_eq!(db.query_row("SELECT byte_size FROM asset_objects WHERE sha256=?1",
                [&[0xabu8;32][..]],|r|r.get::<_,i64>(0))?,12);
            assert_eq!(db.query_row("SELECT count(*) FROM policy_versions WHERE policy_id=?1",
                [&[b'z';16][..]],|r|r.get::<_,i64>(0))?,0);
            let denied=db.execute("DELETE FROM asset_objects WHERE sha256=?1",[&[0xabu8;32][..]]);
            assert!(matches!(denied,Err(rusqlite::Error::SqliteFailure(code,_))
                if code.code==rusqlite::ErrorCode::ReadOnly));
            for name in &views {
                let quoted=name.replace('"',"\"\"");
                let mut stmt=db.prepare(&format!("SELECT * FROM \"{quoted}\" LIMIT 1"))
                    .unwrap_or_else(|e|panic!("approved view {name} prepare: {e}"));
                let mut rows=stmt.query([])?;
                while rows.next()?.is_some(){}
            }
            eprintln!("DC02 approved views executed: {}",views.len());
            Ok(())
        }).unwrap();
        runtime.checkpoint().unwrap().wait(wait).unwrap();
        assert!(runtime.close(wait));
        let _maintenance=Owner::acquire(&factory.installation.root).unwrap();
        let raw=Connection::open_with_flags(factory.installation.path().unwrap(),OpenFlags::SQLITE_OPEN_READ_ONLY).unwrap();
        assert_eq!(raw.query_row("PRAGMA integrity_check",[],|r|r.get::<_,String>(0)).unwrap(),"ok");
        assert!(!raw.prepare("PRAGMA foreign_key_check").unwrap().query([]).unwrap().next().unwrap().is_some());
    }
    // Explicitly executed in dedicated CI with DB-06 fixtures; never silently pass missing fixtures.
    #[test] #[ignore="requires independently generated DB-06 fixtures"] fn a_wal(){exercise(b'A',Journal::Wal);}
    #[test] #[ignore="requires independently generated DB-06 fixtures"] fn a_delete(){exercise(b'A',Journal::Delete);}
    #[test] #[ignore="requires independently generated DB-06 fixtures"] fn s_wal(){exercise(b'S',Journal::Wal);}
    #[test] #[ignore="requires independently generated DB-06 fixtures"] fn s_delete(){exercise(b'S',Journal::Delete);}
    #[test] #[ignore="requires independently generated DB-06 fixtures"] fn t_wal(){exercise(b'T',Journal::Wal);}
    #[test] #[ignore="requires independently generated DB-06 fixtures"] fn t_delete(){exercise(b'T',Journal::Delete);}
}
