use super::{Identity, MAX_FDS, MAX_PIDS};
use std::collections::BTreeMap;
use std::fs::{self, File};
use std::io::{BufRead, BufReader, Read};
use std::os::unix::fs::MetadataExt;
use std::path::{Path, PathBuf};
use std::time::Instant;

fn process(pid: i32) -> PathBuf {
    Path::new("/proc").join(pid.to_string())
}

pub(super) fn pids() -> Vec<i32> {
    let Ok(entries) = fs::read_dir("/proc") else {
        return Vec::new();
    };
    entries
        .flatten()
        .filter_map(|e| e.file_name().to_str()?.parse().ok())
        .take(MAX_PIDS)
        .collect()
}

fn limited(path: &Path, limit: u64) -> Option<Vec<u8>> {
    let mut bytes = Vec::new();
    File::open(path)
        .ok()?
        .take(limit + 1)
        .read_to_end(&mut bytes)
        .ok()?;
    (bytes.len() as u64 <= limit).then_some(bytes)
}

fn effective_uid() -> u32 {
    unsafe extern "C" {
        fn geteuid() -> u32;
    }
    // geteuid takes no arguments or pointers and cannot fail on Linux.
    unsafe { geteuid() }
}

pub(super) fn identity(pid: i32) -> Option<Identity> {
    let dir = process(pid);
    if fs::metadata(&dir).ok()?.uid() != effective_uid() {
        return None;
    }
    let exe = fs::read_link(dir.join("exe")).ok()?;
    let raw = limited(&dir.join("stat"), 4096)?;
    let (parent, start) = parent_and_start(&raw)?;
    Some(Identity { exe, parent, start })
}

fn parent_and_start(raw: &[u8]) -> Option<(i32, u64)> {
    // comm is parenthesized and can contain whitespace, ')' or non-UTF8.
    let rest = &raw[raw.iter().rposition(|b| *b == b')')? + 1..];
    let mut fields = std::str::from_utf8(rest).ok()?.split_ascii_whitespace();
    let parent = fields.nth(1)?.parse().ok()?; // field 4
    let start = fields.nth(17)?.parse().ok()?; // field 22
    Some((parent, start))
}

pub(super) fn cwd(pid: i32) -> Option<PathBuf> {
    scoped_cwd(&process(pid), Path::new("/proc/self"), effective_uid())
}

fn scoped_cwd(dir: &Path, observer: &Path, uid: u32) -> Option<PathBuf> {
    // /proc/PID may be reported as root-owned for a nondumpable process.
    // Verify real and effective IDs before reading a candidate's arguments.
    let status = limited(&dir.join("status"), 32 * 1024)?;
    let real_effective = status
        .split(|b| *b == b'\n')
        .find_map(|l| l.strip_prefix(b"Uid:"))?;
    let mut ids = std::str::from_utf8(real_effective)
        .ok()?
        .split_ascii_whitespace();
    if ids.next()?.parse::<u32>().ok()? != uid || ids.next()?.parse::<u32>().ok()? != uid {
        return None;
    }
    // Paths in other mount namespaces and listeners in other network namespaces
    // are not evidence about the hook's local checkout or network.
    for name in ["ns/mnt", "ns/net"] {
        if fs::read_link(dir.join(name)).ok()? != fs::read_link(observer.join(name)).ok()? {
            return None;
        }
    }
    fs::read_link(dir.join("cwd")).ok()
}

pub(super) fn argv(pid: i32) -> Option<Vec<u8>> {
    limited(&process(pid).join("cmdline"), 8192)
}

fn tcp_listener(line: &str) -> Option<(u64, u16)> {
    let mut fields = line.split_ascii_whitespace();
    let (address, port) = fields.nth(1)?.split_once(':')?;
    if fields.nth(1)? != "0A" {
        return None;
    }
    let local = match address.len() {
        8 => {
            let bytes = u32::from_str_radix(address, 16).ok()?.to_ne_bytes();
            bytes == [0; 4] || bytes[0] == 127
        }
        32 => {
            let mut ip = [0; 16];
            for (dest, word) in ip.chunks_mut(4).zip(address.as_bytes().chunks_exact(8)) {
                dest.copy_from_slice(
                    &u32::from_str_radix(std::str::from_utf8(word).ok()?, 16)
                        .ok()?
                        .to_ne_bytes(),
                );
            }
            let ip = std::net::Ipv6Addr::from(ip);
            ip.is_loopback() || ip.is_unspecified()
        }
        _ => false,
    };
    let port = u16::from_str_radix(port, 16).ok()?;
    if !local || port == 0 {
        return None;
    }
    Some((fields.nth(5)?.parse().ok()?, port))
}

#[derive(Default)]
pub(super) struct Sockets {
    // Networks have one inode per socket. Fetch once, lazily after recognizing
    // a launch, and join only with socket descriptors of that process.
    ports: Option<BTreeMap<u64, u16>>,
}

impl Sockets {
    fn snapshot(deadline: Instant) -> Option<BTreeMap<u64, u16>> {
        let mut ports = BTreeMap::new();
        for table in ["/proc/self/net/tcp", "/proc/self/net/tcp6"] {
            let f = match File::open(table) {
                Ok(f) => f,
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => continue,
                Err(_) => return None,
            };
            let mut input = BufReader::new(f.take(512 * 1024));
            let mut line = String::new();
            while Instant::now() < deadline {
                line.clear();
                if input.read_line(&mut line).ok()? == 0 {
                    if input.get_ref().limit() == 0 {
                        return None;
                    }
                    break;
                }
                if let Some((inode, port)) = tcp_listener(&line) {
                    ports.insert(inode, port);
                }
            }
            if Instant::now() >= deadline {
                return None;
            }
        }
        Some(ports)
    }

    pub(super) fn port(&mut self, pid: i32, deadline: Instant) -> Option<u16> {
        if self.ports.is_none() {
            self.ports = Some(Self::snapshot(deadline).unwrap_or_default());
        }
        let ports = self.ports.as_ref()?;
        if ports.is_empty() {
            return None;
        }
        let mut found = None;
        for (i, entry) in fs::read_dir(process(pid).join("fd")).ok()?.enumerate() {
            if i >= MAX_FDS || Instant::now() >= deadline {
                return None;
            }
            let Ok(link) = fs::read_link(entry.ok()?.path()) else {
                continue;
            };
            let inode = link
                .to_str()
                .and_then(|s| s.strip_prefix("socket:["))
                .and_then(|s| s.strip_suffix(']'))
                .and_then(|n| n.parse::<u64>().ok());
            if let Some(port) = inode.and_then(|n| ports.get(&n)).copied() {
                if found.is_some_and(|p| p != port) {
                    return None;
                }
                found = Some(port);
            }
        }
        found
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reads_start_time_after_a_process_name_with_parentheses() {
        let raw =
            b"899 (name ) (\xff) S 31 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 987654 23";
        assert_eq!(parent_and_start(raw), Some((31, 987654)));
        assert_eq!(parent_and_start(b"899 (gone) S 31"), None);
    }

    #[test]
    fn requires_both_user_ids_and_both_namespace_links() {
        use std::os::unix::fs::symlink;
        let base =
            std::env::temp_dir().join(format!("mainframe-proc-scope-{}", std::process::id()));
        fs::create_dir(&base).unwrap();
        struct Cleanup(PathBuf);
        impl Drop for Cleanup {
            fn drop(&mut self) {
                let _ = fs::remove_dir_all(&self.0);
            }
        }
        let _owned = Cleanup(base.clone());
        let target = base.join("target");
        let observer = base.join("observer");
        for dir in [&target, &observer] {
            fs::create_dir_all(dir.join("ns")).unwrap();
            symlink("mnt:[23]", dir.join("ns/mnt")).unwrap();
            symlink("net:[42]", dir.join("ns/net")).unwrap();
        }
        let cwd = Path::new("/worktree");
        symlink(cwd, target.join("cwd")).unwrap();
        for (ids, expected) in [
            ("501 501 501 501", Some(cwd)),
            ("502 501 501 501", None),
            ("501 502 501 501", None),
            ("501", None),
        ] {
            fs::write(target.join("status"), format!("Name: app\nUid: {ids}\n")).unwrap();
            assert_eq!(scoped_cwd(&target, &observer, 501).as_deref(), expected);
        }
        fs::write(target.join("status"), "Uid: 501 501 501 501\n").unwrap();
        for (namespace, original) in [("ns/net", "net:[42]"), ("ns/mnt", "mnt:[23]")] {
            let path = target.join(namespace);
            fs::remove_file(&path).unwrap();
            assert_eq!(scoped_cwd(&target, &observer, 501), None);
            symlink("other", &path).unwrap();
            assert_eq!(scoped_cwd(&target, &observer, 501), None);
            fs::remove_file(&path).unwrap();
            symlink(original, path).unwrap();
        }
    }

    #[test]
    fn joins_local_listening_sockets_by_inode() {
        for addr in ["0100007F", "00000000", "00000000000000000000000001000000"] {
            let line = format!(" 1: {addr}:1F90 00000000:0000 0A 0:0 00:0 0 501 0 32 1");
            assert_eq!(tcp_listener(&line), Some((32, 8080)));
            assert_eq!(tcp_listener(&line.replace("0A", "01")), None);
            assert_eq!(tcp_listener(&line.replace(addr, "0101A8C0")), None);
        }
    }
}
