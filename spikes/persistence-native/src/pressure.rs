//! Advisory storage admission. No reservation, cleanup or silent retry.
use std::{path::Path,fs,time::{Duration,Instant},sync::{Arc,Mutex}};
use crate::scheduler::WriteError;

#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub(crate) struct Pressure {pub available:u64,pub wal_bytes:u64}
#[derive(Clone)]
pub(crate) struct Policy{
    reserve:u64, wal_notice:u64, interval:Duration,
    probe:Arc<dyn Fn(&Path)->std::io::Result<u64>+Send+Sync>,
    last_tick:Arc<Mutex<Option<Instant>>>,
}
impl Policy{
    pub(crate) fn new(reserve:u64,wal_notice:u64,interval:Duration)->Result<Self,WriteError>{
        if reserve==0||wal_notice==0||interval.is_zero(){return Err(WriteError::InvalidSize)}
        Ok(Self{reserve,wal_notice,interval,probe:Arc::new(available),last_tick:Arc::new(Mutex::new(None))})
    }
    pub(crate) fn snapshot(&self,db:&Path)->Result<Pressure,WriteError>{
        let dir=db.parent().ok_or(WriteError::SpaceUnavailable)?;
        let available=(self.probe)(dir).map_err(|_|WriteError::SpaceUnavailable)?;
        let mut path=db.as_os_str().to_os_string();path.push("-wal");
        let wal_bytes=match fs::symlink_metadata(path){
            Ok(m) if m.is_file()&&!m.file_type().is_symlink()=>m.len(),
            Ok(_)=>return Err(WriteError::SpaceUnavailable),
            Err(e) if e.kind()==std::io::ErrorKind::NotFound=>0,
            Err(_)=>return Err(WriteError::SpaceUnavailable),
        };
        Ok(Pressure{available,wal_bytes})
    }
    pub(crate) fn admit(&self,db:&Path,estimated_growth:u64)->Result<(),WriteError>{
        let required=self.reserve.checked_add(estimated_growth).ok_or(WriteError::DiskPressure)?;
        if self.snapshot(db)?.available<required{return Err(WriteError::DiskPressure)}
        Ok(())
    }
    pub(crate) fn due(&self,db:&Path)->Result<bool,WriteError>{
        let pressure=self.snapshot(db)?;
        if pressure.available>=self.reserve&&pressure.wal_bytes<self.wal_notice{return Ok(false)}
        let mut last=self.last_tick.lock().unwrap();
        if last.is_some_and(|t|t.elapsed()<self.interval){return Ok(false)}
        *last=Some(Instant::now());Ok(true)
    }
    #[cfg(test)]
    pub(crate) fn with_probe(mut self,f:impl Fn(&Path)->std::io::Result<u64>+Send+Sync+'static)->Self{
        self.probe=Arc::new(f);self
    }
}
#[cfg(windows)]
fn available(dir:&Path)->std::io::Result<u64>{
    use std::{os::windows::ffi::OsStrExt,ptr};
    #[link(name="kernel32")]
    unsafe extern "system"{
        fn GetDiskFreeSpaceExW(path:*const u16,available:*mut u64,total:*mut u64,free:*mut u64)->i32;
    }
    let mut path:Vec<u16>=dir.as_os_str().encode_wide().collect();
    if path.contains(&0){return Err(std::io::Error::from(std::io::ErrorKind::InvalidInput))}
    path.push(0);let mut result=0;
    // SAFETY: NUL terminated path and writable 64-bit output; unused outputs NULL.
    if unsafe{GetDiskFreeSpaceExW(path.as_ptr(),&mut result,ptr::null_mut(),ptr::null_mut())}==0{
        return Err(std::io::Error::last_os_error())
    }
    Ok(result)
}
// Exact glibc x86_64 ABI only. Other Unix targets fail closed until qualified.
#[cfg(all(target_os="linux",target_arch="x86_64",target_env="gnu"))]
fn available(dir:&Path)->std::io::Result<u64>{
    use std::{ffi::CString,os::unix::ffi::OsStrExt};
    #[repr(C)]
    struct Statvfs{
        bsize:u64,frsize:u64,blocks:u64,bfree:u64,bavail:u64,
        files:u64,ffree:u64,favail:u64,fsid:u64,flag:u64,namemax:u64,spare:[i32;6],
    }
    unsafe extern "C"{fn statvfs(path:*const std::ffi::c_char,buf:*mut Statvfs)->i32;}
    let path=CString::new(dir.as_os_str().as_bytes()).map_err(|_|std::io::ErrorKind::InvalidInput)?;
    let mut result=std::mem::MaybeUninit::<Statvfs>::zeroed();
    // SAFETY: layout matches glibc bits/statvfs.h on x86_64 GNU, path owned.
    if unsafe{statvfs(path.as_ptr(),result.as_mut_ptr())}!=0{return Err(std::io::Error::last_os_error())}
    let result=unsafe{result.assume_init()};
    if result.frsize==0||result.bavail>result.blocks{return Err(std::io::ErrorKind::InvalidData.into())}
    result.bavail.checked_mul(result.frsize).ok_or_else(||std::io::ErrorKind::InvalidData.into())
}
#[cfg(not(any(windows,all(target_os="linux",target_arch="x86_64",target_env="gnu"))))]
fn available(_: &Path)->std::io::Result<u64>{Err(std::io::ErrorKind::Unsupported.into())}

#[cfg(test)]
mod tests{
    use super::*;
    use crate::admission::tests::Fixture;
    #[test]fn native_space_probe(){
        let f=Fixture::new();assert!(available(&f.root).unwrap()>0);
        assert!(available(&f.root.join("missing")).is_err());
    }
    #[test]fn reserve_and_overflow(){
        let f=Fixture::new();let path=f.root.join("db.sqlite");
        let p=Policy::new(100,50,Duration::from_secs(60)).unwrap().with_probe(|_|Ok(110));
        assert_eq!(p.admit(&path,10),Ok(()));
        assert_eq!(p.admit(&path,11),Err(WriteError::DiskPressure));
        assert_eq!(p.admit(&path,u64::MAX),Err(WriteError::DiskPressure));
        assert!(!p.due(&path).unwrap());
        fs::write(f.root.join("db.sqlite-wal"),[0u8;50]).unwrap();
        assert!(p.due(&path).unwrap());assert!(!p.due(&path).unwrap());
    }
    #[test]fn probe_failure_never_admits(){
        let f=Fixture::new();let path=f.root.join("db.sqlite");
        let p=Policy::new(1,1,Duration::from_secs(1)).unwrap().with_probe(|_|Err(std::io::ErrorKind::PermissionDenied.into()));
        assert_eq!(p.admit(&path,1),Err(WriteError::SpaceUnavailable));
    }
}
