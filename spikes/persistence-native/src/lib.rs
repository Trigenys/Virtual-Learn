//! Narrow feasibility probe, not the production persistence runtime.
use rusqlite::{Connection, params};
use std::panic::catch_unwind;
use std::ffi::CStr;

mod admission;
mod scheduler;
mod runtime;
mod transaction;
mod persistence_port;
mod persistence_sqlite;
mod pressure;
#[cfg(test)] mod recovery_tests;
#[cfg(all(test,target_os="linux"))] mod vm_lab;
#[cfg(windows)] mod windows_security;

const SOURCE: &str = "2026-10-16 14:45:20 555e07ef33f69a0957d24d8e555b702464a131d6f1607f4c3c1e4551e8e6ca76";

pub(crate) fn configure(db: &Connection, option: i32, expected: bool) -> Result<(), i32> {
    let mut actual = -1;
    // SAFETY: db owns a valid SQLite handle throughout this call, config
    // options used below take an int and pointer to a writable int.
    let code = unsafe {
        libsqlite3_sys::sqlite3_db_config(db.handle(), option, i32::from(expected), &mut actual as *mut i32)
    };
    if code != 0 || actual != i32::from(expected) { return Err(3); }
    let code = unsafe { libsqlite3_sys::sqlite3_db_config(db.handle(), option, -1i32, &mut actual as *mut i32) };
    if code != 0 || actual != i32::from(expected) { return Err(3); }
    Ok(())
}

pub(crate) fn verify_native() -> Result<(), i32> {
    // SAFETY: SQLite exposes process-lifetime static NUL-terminated strings.
    let id = unsafe { CStr::from_ptr(libsqlite3_sys::sqlite3_sourceid()) };
    if rusqlite::version_number() != 3_054_001 || id.to_bytes() != SOURCE.as_bytes()
        || unsafe { libsqlite3_sys::sqlite3_threadsafe() } == 0 { return Err(1); }
    Ok(())
}

pub fn probe(value: i64) -> Result<(), i32> {
    // All operations are on a disposable in-memory database. No user path,
    // handles, SQL strings, allocations or pointers cross the external ABI.
    verify_native()?;
    let db = Connection::open_in_memory().map_err(|_| 2)?;
    let source: String = db.query_row("SELECT sqlite_source_id()", [], |r| r.get(0)).map_err(|_| 2)?;
    if source != SOURCE { return Err(1); }
    for (flag, expected) in [(1010, true), (1017, false), (1005, false), (1002, true)] {
        configure(&db, flag, expected)?;
    }
    db.execute_batch("CREATE TABLE fixture(id BLOB PRIMARY KEY CHECK(length(id)=16), reading INTEGER NOT NULL) STRICT;")
        .map_err(|_| 4)?;
    let key = [0xabu8; 16];
    db.execute("INSERT INTO fixture VALUES (?1,?2)", params![&key[..], value]).map_err(|_| 4)?;
    let actual: (Vec<u8>, i64) = db.query_row("SELECT id, reading FROM fixture", [], |r| Ok((r.get(0)?, r.get(1)?))).map_err(|_| 4)?;
    if actual.0 != key || actual.1 != value { return Err(4); }
    if db.query_row("SELECT load_extension('untrusted')", [], |r| r.get::<_, String>(0)).is_ok() { return Err(3); }
    db.close().map_err(|_| 4)?;
    Ok(())
}

#[unsafe(no_mangle)]
pub extern "C" fn vl_probe_abi_version() -> u32 { 1 }

#[unsafe(no_mangle)]
pub extern "C" fn vl_probe_roundtrip(input: i64) -> i32 {
    match catch_unwind(|| probe(input)) {
        Ok(Ok(())) => 0,
        Ok(Err(code)) => code,
        Err(_) => 5,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test] fn exact_identity_and_signed_roundtrip() {
        for value in [i64::MIN, -9_007_199_254_740_993, 0, 9_007_199_254_740_993, i64::MAX] {
            assert_eq!(probe(value), Ok(()));
            assert_eq!(vl_probe_roundtrip(value), 0);
        }
    }
    #[test] fn abi_is_fixed() { assert_eq!(vl_probe_abi_version(), 1); }
}
