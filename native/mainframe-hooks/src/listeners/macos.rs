use super::{Identity, MAX_PIDS};
use std::ffi::OsStr;
use std::os::unix::ffi::OsStrExt;
use std::path::PathBuf;
use std::time::Instant;

unsafe extern "C" {
    fn mf_pids(pids: *mut i32, bytes: i32) -> i32;
    fn mf_identity(pid: i32, exe: *mut u8, capacity: i32, parent: *mut i32, start: *mut u64)
        -> i32;
    fn mf_cwd(pid: i32, out: *mut u8, capacity: i32) -> i32;
    fn mf_argv(pid: i32, out: *mut u8, capacity: i32) -> i32;
    fn mf_port(pid: i32) -> u16;
}

pub(super) fn pids() -> Vec<i32> {
    let mut ids = vec![0; MAX_PIDS];
    // The output pointer is valid for exactly the supplied number of bytes.
    let count = unsafe { mf_pids(ids.as_mut_ptr(), (ids.len() * size_of::<i32>()) as i32) };
    ids.truncate(count.max(0) as usize);
    ids
}

pub(super) fn identity(pid: i32) -> Option<Identity> {
    let mut exe = [0; 4096];
    let (mut parent, mut start) = (0, 0);
    // libproc writes at most exe.len() bytes, and scalars are writable and aligned.
    let valid = unsafe {
        mf_identity(
            pid,
            exe.as_mut_ptr(),
            exe.len() as i32,
            &mut parent,
            &mut start,
        )
    };
    let end = exe.iter().position(|b| *b == 0)?;
    (valid == 1).then(|| Identity {
        exe: PathBuf::from(OsStr::from_bytes(&exe[..end])),
        parent,
        start,
    })
}

pub(super) fn cwd(pid: i32) -> Option<PathBuf> {
    let mut path = [0; 1024];
    // Only the returned initialized bytes are used; capacity matches the array.
    let size = unsafe { mf_cwd(pid, path.as_mut_ptr(), path.len() as i32) };
    (size > 0).then(|| PathBuf::from(OsStr::from_bytes(&path[..size as usize])))
}

pub(super) fn argv(pid: i32) -> Option<Vec<u8>> {
    let mut bytes = vec![0; 8192];
    // The shim copies only complete argv into this allocation, up to its length.
    let size = unsafe { mf_argv(pid, bytes.as_mut_ptr(), bytes.len() as i32) };
    bytes.truncate(size as usize);
    (!bytes.is_empty()).then_some(bytes)
}

#[derive(Default)]
pub(super) struct Sockets {}
impl Sockets {
    pub(super) fn port(&mut self, pid: i32, deadline: Instant) -> Option<u16> {
        if Instant::now() >= deadline {
            return None;
        }
        // Scalar input/output; the shim bounds its local descriptor inspection.
        let port = unsafe { mf_port(pid) };
        (port != 0).then_some(port)
    }
}
