//! Windows owner admission, using handles instead of a second pathname ACL check.
//! Only private, locally fixed NTFS installations. No ACL mutations here.
use std::{ffi::c_void, fs::{File,OpenOptions}, os::windows::{fs::OpenOptionsExt,io::AsRawHandle}, path::{Path,Component,Prefix}, ptr};
use crate::runtime::RuntimeError;
type Result<T> = std::result::Result<T,RuntimeError>;
type Handle = *mut c_void;
const READ_CONTROL:u32=0x20000;
const READ_ATTRIBUTES:u32=0x80;
const REPARSE:u32=0x400;
const DIRECTORY:u32=0x10;
const OPEN_REPARSE:u32=0x00200000;
const BACKUP_SEMANTICS:u32=0x02000000;
const SHARE_RW:u32=3;
#[repr(C)]
struct FileInfo {
    attributes:u32, creation:[u32;2], access:[u32;2], write:[u32;2],
    volume:u32, size_high:u32,size_low:u32, links:u32,index_high:u32,index_low:u32,
}
#[repr(C)]
struct Acl { revision:u8,reserved:u8,size:u16,count:u16,reserved2:u16 }
#[repr(C)]
struct AceHeader { kind:u8,flags:u8,size:u16 }
#[link(name="kernel32")]
unsafe extern "system" {
    fn GetCurrentProcess()->Handle;
    fn CloseHandle(h:Handle)->i32;
    fn LocalFree(p:Handle)->Handle;
    fn GetDriveTypeW(root:*const u16)->u32;
    fn GetFileInformationByHandle(h:Handle,info:*mut FileInfo)->i32;
    fn GetVolumeInformationByHandleW(h:Handle,name:*mut u16,name_len:u32,serial:*mut u32,max_component:*mut u32,flags:*mut u32,fs:*mut u16,fs_len:u32)->i32;
}
#[link(name="advapi32")]
unsafe extern "system" {
    fn OpenProcessToken(h:Handle,access:u32,token:*mut Handle)->i32;
    fn GetTokenInformation(token:Handle,kind:i32,buffer:Handle,len:u32,needed:*mut u32)->i32;
    fn GetSecurityInfo(h:Handle,kind:i32,flags:u32,owner:*mut Handle,group:*mut Handle,dacl:*mut Handle,sacl:*mut Handle,descriptor:*mut Handle)->u32;
    fn GetAce(acl:Handle,index:u32,ace:*mut Handle)->i32;
    fn IsValidAcl(acl:Handle)->i32;
    fn IsValidSid(sid:Handle)->i32;
    fn EqualSid(a:Handle,b:Handle)->i32;
    fn IsWellKnownSid(sid:Handle,kind:i32)->i32;
}
struct Token(Handle);
impl Drop for Token {fn drop(&mut self){unsafe{CloseHandle(self.0);}}}
struct Descriptor(Handle);
impl Drop for Descriptor {fn drop(&mut self){if !self.0.is_null(){unsafe{LocalFree(self.0);}}}}

fn user_buffer()->Result<Vec<usize>>{
    let mut raw=ptr::null_mut();
    // SAFETY: token out-pointer, then aligned storage sized by Win32.
    if unsafe{OpenProcessToken(GetCurrentProcess(),8,&mut raw)}==0{return Err(RuntimeError::Security)}
    let token=Token(raw);
    let mut size=0;
    unsafe{GetTokenInformation(token.0,1,ptr::null_mut(),0,&mut size);}
    if size==0||size>65536{return Err(RuntimeError::Security)}
    let mut data=vec![0usize;(size as usize).div_ceil(std::mem::size_of::<usize>())];
    if unsafe{GetTokenInformation(token.0,1,data.as_mut_ptr().cast(),size,&mut size)}==0{return Err(RuntimeError::Security)}
    Ok(data)
}
fn trusted(sid:Handle,user:Handle)->bool{
    // SAFETY: caller supplies SID pointers owned by OS descriptor/token buffers.
    !sid.is_null() && !user.is_null() && unsafe{
        IsValidSid(sid)!=0 && IsValidSid(user)!=0 &&
        (EqualSid(sid,user)!=0 || IsWellKnownSid(sid,22)!=0 || IsWellKnownSid(sid,26)!=0)
    }
}
pub(crate) fn private_acl(file:&File)->Result<()> {
    let user=user_buffer()?;
    // TOKEN_USER starts with the SID pointer of SID_AND_ATTRIBUTES.
    let user_sid=user[0] as Handle;
    let(mut owner,mut dacl,mut desc)=(ptr::null_mut(),ptr::null_mut(),ptr::null_mut());
    // SAFETY: handle valid for lifetime of file; output buffers owned by descriptor.
    let rc=unsafe{GetSecurityInfo(file.as_raw_handle(),1,5,&mut owner,ptr::null_mut(),&mut dacl,ptr::null_mut(),&mut desc)};
    let _guard=Descriptor(desc);
    if rc!=0||desc.is_null()||dacl.is_null()||!trusted(owner,user_sid)||unsafe{IsValidAcl(dacl)}==0{return Err(RuntimeError::Security)}
    let count=unsafe{(*dacl.cast::<Acl>()).count};
    for i in 0..u32::from(count){
        let mut ace=ptr::null_mut();
        if unsafe{GetAce(dacl,i,&mut ace)}==0||ace.is_null(){return Err(RuntimeError::Security)}
        let header=unsafe{&*ace.cast::<AceHeader>()};
        // Conservative supported ACE types: ordinary allow/deny only.
        if header.size<16 || !matches!(header.kind,0|1){return Err(RuntimeError::Security)}
        // Layout ACCESS_ALLOWED_ACE: header (4), mask (4), SID begins at byte 8.
        if header.kind==0 && !trusted(unsafe{ace.cast::<u8>().add(8).cast()},user_sid){return Err(RuntimeError::Security)}
    }
    Ok(())
}
fn info(file:&File)->Result<FileInfo>{
    let mut result=std::mem::MaybeUninit::<FileInfo>::zeroed();
    if unsafe{GetFileInformationByHandle(file.as_raw_handle(),result.as_mut_ptr())}==0{return Err(RuntimeError::Security)}
    Ok(unsafe{result.assume_init()})
}
fn drive(root:&Path)->Result<()>{
    let letter=match root.components().next(){
        Some(Component::Prefix(p))=>match p.kind(){Prefix::Disk(d)|Prefix::VerbatimDisk(d)=>d,_=>return Err(RuntimeError::Security)},
        _=>return Err(RuntimeError::Security),
    };
    let path=[u16::from(letter),58,92,0];
    if unsafe{GetDriveTypeW(path.as_ptr())}!=3{return Err(RuntimeError::Security)}
    Ok(())
}
fn fixed_ntfs(file:&File)->Result<()>{
    let mut flags=0;let mut fs=[0u16;32];
    if unsafe{GetVolumeInformationByHandleW(file.as_raw_handle(),ptr::null_mut(),0,ptr::null_mut(),ptr::null_mut(),&mut flags,fs.as_mut_ptr(),fs.len() as u32)}==0
        || flags&8==0 || &fs[..5]!=[78,84,70,83,0] {return Err(RuntimeError::Security)}
    Ok(())
}

pub(crate) fn pin_parents(root:&Path)->Result<Vec<File>>{
    drive(root)?;
    // Acquire top-down. A pinned directory denies deletion/rename until all
    // descendant handles have been dropped. The drive root itself is not renamed.
    let mut ancestors:Vec<&Path>=root.ancestors().skip(1).filter(|p|p.parent().is_some() && p.has_root()).collect();
    ancestors.reverse();
    let mut pins=Vec::with_capacity(ancestors.len());
    for path in ancestors{
        let file=OpenOptions::new().access_mode(READ_ATTRIBUTES).share_mode(SHARE_RW)
            .custom_flags(BACKUP_SEMANTICS|OPEN_REPARSE).open(path).map_err(|_|RuntimeError::Security)?;
        let actual=info(&file)?;
        if actual.attributes&REPARSE!=0||actual.attributes&DIRECTORY==0{return Err(RuntimeError::Security)}
        fixed_ntfs(&file)?;
        pins.push(file);
    }
    Ok(pins)
}

pub(crate) fn pin_root(root:&Path)->Result<File>{
    drive(root)?;
    let dir=OpenOptions::new().access_mode(READ_CONTROL|READ_ATTRIBUTES).share_mode(SHARE_RW)
        .custom_flags(BACKUP_SEMANTICS|OPEN_REPARSE).open(root).map_err(|_|RuntimeError::Security)?;
    let i=info(&dir)?;
    if i.attributes&REPARSE!=0||i.attributes&DIRECTORY==0{return Err(RuntimeError::Security)}
    fixed_ntfs(&dir)?;private_acl(&dir)?;
    Ok(dir)
}
pub(crate) fn marker_options(options:&mut OpenOptions){
    options.share_mode(SHARE_RW).custom_flags(OPEN_REPARSE);
}
pub(crate) fn check_marker(root:&File,marker:&File,path:&Path)->Result<()>{
    let actual=info(marker)?;let parent=info(root)?;
    if actual.attributes&(REPARSE|DIRECTORY)!=0||actual.links!=1||actual.size_high!=0||actual.size_low!=1||actual.volume!=parent.volume{return Err(RuntimeError::Security)}
    // No FILE_SHARE_DELETE on held handles. Compare current pathname binding
    // using a metadata-only handle (no byte read, so works while locked).
    let again=OpenOptions::new().access_mode(READ_ATTRIBUTES|READ_CONTROL).share_mode(SHARE_RW)
        .custom_flags(OPEN_REPARSE).open(path).map_err(|_|RuntimeError::Security)?;
    let current=info(&again)?;
    if current.attributes&REPARSE!=0 || (actual.volume,actual.index_high,actual.index_low)!=(current.volume,current.index_high,current.index_low){return Err(RuntimeError::Security)}
    fixed_ntfs(marker)?;private_acl(marker)?;
    Ok(())
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::{admission::tests::Fixture,runtime::Owner};
    use std::{fs,process::Command};

    fn icacls(path:&Path,args:&[&str]){
        let output=Command::new("icacls").arg(path).args(args).output().unwrap();
        assert!(output.status.success(),"icacls: {} {}",String::from_utf8_lossy(&output.stdout),String::from_utf8_lossy(&output.stderr));
    }
    pub(crate) fn provision_root(root:&Path){
        let who=Command::new("whoami").args(["/user","/fo","csv","/nh"]).output().unwrap();
        assert!(who.status.success());
        let data=String::from_utf8_lossy(&who.stdout);
        let sid=data.split('"').find(|s|s.starts_with("S-1-")).expect("test user SID");
        let grant=format!("*{sid}:(OI)(CI)F");
        icacls(root,&["/reset"]);
        icacls(root,&["/inheritance:r","/grant:r",&grant,"*S-1-5-18:(OI)(CI)F","*S-1-5-32-544:(OI)(CI)F"]);
        drop(pin_root(root).unwrap());
    }
    #[test]fn broad_root_and_marker_acl_refused(){
        let f=Fixture::new();provision_root(&f.root);
        let marker=f.root.join(".virtual-learn-owner.lock");
        fs::write(&marker,b"0").unwrap();
        drop(Owner::acquire(&f.root).unwrap());
        icacls(&marker,&["/grant","*S-1-1-0:(R)"]);
        assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Security)));
        icacls(&marker,&["/remove:g","*S-1-1-0"]);
        icacls(&f.root,&["/grant","*S-1-1-0:(R)"]);
        assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Security)));
        icacls(&f.root,&["/remove:g","*S-1-1-0"]);
        drop(Owner::acquire(&f.root).unwrap());
    }
    #[test]fn hardlink_and_rename_refused(){
        let f=Fixture::new();provision_root(&f.root);
        let marker=f.root.join(".virtual-learn-owner.lock");
        let alias=f.root.join("alias");
        fs::write(&marker,b"0").unwrap();
        fs::hard_link(&marker,&alias).unwrap();
        assert!(matches!(Owner::acquire(&f.root),Err(RuntimeError::Security)));
        fs::remove_file(&alias).unwrap();
        let held=Owner::acquire(&f.root).unwrap();
        assert!(fs::rename(&marker,&alias).is_err());
        drop(held);
        assert!(fs::rename(&marker,&alias).is_ok());
    }
    #[test]fn unc_and_invalid_volume_refused(){
        assert_eq!(drive(Path::new(r"\\server\share")),Err(RuntimeError::Security));
        assert_eq!(drive(Path::new(r"relative")),Err(RuntimeError::Security));
    }

    #[test]fn ancestor_rename_refused_while_owned(){
        let f=Fixture::new();
        let parent=f.root.join("parent");fs::create_dir(&parent).unwrap();
        let root=parent.join("installation");fs::create_dir(&root).unwrap();
        provision_root(&root);
        fs::write(root.join(".virtual-learn-owner.lock"),b"0").unwrap();
        let owner=Owner::acquire(&root).unwrap();
        assert!(fs::rename(&parent,f.root.join("renamed")).is_err());
        drop(owner);
        fs::rename(&parent,f.root.join("renamed")).unwrap();
    }
}
