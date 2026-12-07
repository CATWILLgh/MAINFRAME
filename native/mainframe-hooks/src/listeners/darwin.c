// Use the host SDK's libproc structures. Rust receives paths, start times,
// argv (never environment), and a corroborated TCP port only.
#define __STDC_WANT_LIB_EXT1__ 1
#include <arpa/inet.h>
#include <libproc.h>
#include <stdint.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

int mf_pids(int *pids, int bytes) {
    return proc_listpids(PROC_UID_ONLY, geteuid(), pids, bytes) / (int)sizeof(int);
}

int mf_identity(int pid, char *exe, int capacity, int *parent, uint64_t *start) {
    struct proc_bsdinfo info;
    if (proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &info, sizeof(info)) != sizeof(info)
        || info.pbi_uid != geteuid() || info.pbi_ruid != geteuid()
        || proc_pidpath(pid, exe, capacity) <= 0) return 0;
    *parent = info.pbi_ppid;
    *start = info.pbi_start_tvsec * 1000000ULL + info.pbi_start_tvusec;
    return 1;
}

int mf_cwd(int pid, char *out, int capacity) {
    struct proc_vnodepathinfo paths;
    if (proc_pidinfo(pid, PROC_PIDVNODEPATHINFO, 0, &paths, sizeof(paths)) != sizeof(paths))
        return 0;
    size_t n = strnlen(paths.pvi_cdir.vip_path, sizeof(paths.pvi_cdir.vip_path));
    if (!n || n >= (size_t)capacity || n == sizeof(paths.pvi_cdir.vip_path)) return 0;
    memcpy(out, paths.pvi_cdir.vip_path, n);
    return (int)n;
}

static int copy_argv(const char *raw, size_t size, char *out, int capacity) {
    int argc;
    memcpy(&argc, raw, sizeof(argc));
    if (argc < 1 || argc > 256) return 0;
    const char *end = raw + size;
    const char *p = memchr(raw + sizeof(argc), 0, size - sizeof(argc));
    if (!p) return 0;
    while (p < end && !*p) p++;
    const char *args = p;
    const char *first_end = memchr(args, 0, end - args);
    if (!first_end || memchr(args, '=', first_end - args)) return 0;
    for (int i = 0; i < argc; i++) {
        p = memchr(p, 0, end - p);
        if (!p) return 0;
        p++;
    }
    if (p - args > capacity) return 0;
    memcpy(out, args, p - args);
    return (int)(p - args);
}

int mf_argv(int pid, char *out, int capacity) {
    int mib[] = {CTL_KERN, KERN_PROCARGS2, pid};
    char raw[65536];
    size_t size = sizeof(raw);
    int length = 0;
    if (sysctl(mib, 3, raw, &size, NULL, 0) == 0 && size > sizeof(int) && size <= sizeof(raw)) {
        length = copy_argv(raw, size, out, capacity);
    }
    // Darwin supplies argv and environment together. Retain only argv; clear
    // the kernel scratch buffer even after truncation or a malformed record.
    memset_s(raw, sizeof(raw), 0, sizeof(raw));
    return length;
}

// Return zero for multiple distinct local listener ports. Debug/inspector
// sockets cannot otherwise be distinguished from the application's port.
uint16_t mf_port(int pid) {
    struct proc_fdinfo fds[256];
    int bytes = proc_pidinfo(pid, PROC_PIDLISTFDS, 0, fds, sizeof(fds));
    if (bytes <= 0 || bytes >= (int)sizeof(fds)) return 0;
    uint16_t port = 0;
    for (size_t i = 0; i < (size_t)bytes / sizeof(fds[0]); i++) {
        if (fds[i].proc_fdtype != PROX_FDTYPE_SOCKET) continue;
        struct socket_fdinfo info;
        if (proc_pidfdinfo(pid, fds[i].proc_fd, PROC_PIDFDSOCKETINFO, &info, sizeof(info)) != sizeof(info))
            continue;
        const struct socket_info *s = &info.psi;
        if (s->soi_kind != SOCKINFO_TCP || s->soi_proto.pri_tcp.tcpsi_state != TSI_S_LISTEN)
            continue;
        const struct in_sockinfo *ip = &s->soi_proto.pri_tcp.tcpsi_ini;
        if (s->soi_family == AF_INET) {
            uint32_t addr = ntohl(ip->insi_laddr.ina_46.i46a_addr4.s_addr);
            if (addr != 0 && (addr >> 24) != 127) continue;
        } else if (s->soi_family == AF_INET6) {
            const struct in6_addr *addr = &ip->insi_laddr.ina_6;
            if (!IN6_IS_ADDR_LOOPBACK(addr) && !IN6_IS_ADDR_UNSPECIFIED(addr)) continue;
        } else {
            continue;
        }
        uint16_t found = ntohs((uint16_t)ip->insi_lport);
        if (!found || (port && found != port)) return 0;
        port = found;
    }
    return port;
}
