/* Linux x86-64. Built for one site account and one immutable release. */
#pragma once
#include <errno.h>
#include <fcntl.h>
#include <linux/magic.h>
#include <limits.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/resource.h>
#include <sys/stat.h>
#include <sys/vfs.h>
#include <unistd.h>

#ifndef RELEASE_DIR
#error "supply the matched absolute release directory"
#endif
#define ENTRY RELEASE_DIR "/bin/sophia-niltempus-desktop-session"
#define SESSION RELEASE_DIR "/target/release/sophia"
#define BASE "/sys/fs/cgroup/sophia-pull"
#define LOGIN BASE "/u1000"
#define OWNER LOGIN "/owner"
#define SESSION_GROUP OWNER "/session"
#define INTAKE OWNER "/intake"
#define NATIVE LOGIN "/native"
#define SHELL LOGIN "/shell"
#define USER_ID 1000
#define MIB 1048576UL
#define LOCK ((1024 + 32 * 2 * 4) * MIB)

struct policy {
    const char *path;
    unsigned memory_mib, tasks;
    unsigned leaves, leaf_mib, leaf_tasks;
    bool subtree, migration;
};

static const struct policy groups[] = {
    {LOGIN, 8192, 4096, 0, 0, 0, true, true},
    {OWNER, 4096, 2048, 0, 0, 0, true, true},
    {SESSION_GROUP, 3072, 1536, 0, 0, 0, false, false},
    {INTAKE, 1024, 512, 0, 0, 0, false, true},
    {NATIVE, 3072, 1536, 64, 256, 24, true, false},
    {SHELL, 1024, 512, 32, 128, 24, true, false},
};
#define COUNT (sizeof groups / sizeof groups[0])

static inline void leaf_path(char path[PATH_MAX], const struct policy *g, unsigned i)
{
    snprintf(path, PATH_MAX, "%s/p%u", g->path, i);
}

static inline bool canonical(const char *path)
{
    char actual[PATH_MAX];
    struct stat s;
    if (path[0] != '/' || !realpath(path, actual) || strcmp(path, actual))
        return false;
    for (;;) {
        if (lstat(actual, &s) || s.st_uid || (s.st_mode & 022)) return false;
        char *slash = strrchr(actual, '/');
        if (slash == actual) return true;
        *slash = 0;
    }
}

static inline bool line_is(const char *path, const char *value)
{
    FILE *f = fopen(path, "re");
    if (!f) return false;
    char line[256];
    bool ok = fgets(line, sizeof line, f) && !strcmp(line, value)
        && fgetc(f) == EOF && !ferror(f);
    return fclose(f) == 0 && ok;
}

static inline bool delegated(void)
{
    struct statfs fs;
    return canonical(BASE) && !statfs(BASE, &fs) && fs.f_type == CGROUP2_SUPER_MAGIC
        && canonical("/sys/fs/cgroup/cgroup.procs")
        && canonical(BASE "/cgroup.procs") && canonical(BASE "/cgroup.threads")
        && canonical(BASE "/cgroup.subtree_control") && canonical(BASE "/cgroup.kill")
        && canonical(BASE "/memory.max") && canonical(BASE "/memory.swap.max")
        && canonical(BASE "/pids.max") && line_is(BASE "/cgroup.type", "domain\n")
        && line_is("/proc/sys/kernel/io_uring_disabled", "0\n");
}
