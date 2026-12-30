/* Matched session_command only, after the optional bus launcher. */
#define _GNU_SOURCE
#include "policy.h"

static bool control(const char *file, const char *expected)
{
    struct stat s;
    return !lstat(file, &s) && s.st_uid == 0 && !(s.st_mode & 022)
        && line_is(file, expected);
}

static bool number(const char *file, unsigned long value)
{
    char expected[32];
    snprintf(expected, sizeof expected, "%lu\n", value);
    return control(file, expected);
}

static bool check(const char *path, unsigned memory, unsigned tasks, bool migration)
{
    if (!canonical(path) || chdir(path) || !line_is("cgroup.type", "domain\n"))
        return false;
    struct stat s;
    return number("memory.max", memory * MIB) && number("pids.max", tasks)
        && control("memory.high", "max\n")
        && number("memory.swap.max", 0) && !stat("cgroup.procs", &s)
        && s.st_uid == (migration ? USER_ID : 0) && !(s.st_mode & 022)
        && (access("cgroup.procs", W_OK) == 0) == migration;
}

int main(int argc, char **argv)
{
    struct rlimit limit;
    int cwd = open(".", O_DIRECTORY | O_CLOEXEC);
    if (argc < 4 || strcmp(argv[1], SESSION) || strcmp(argv[2], "session")
        || strcmp(argv[3], "run") || getuid() != USER_ID || geteuid() != USER_ID
        || cwd < 0 || !delegated() || !canonical(SESSION)
        || !line_is("/proc/self/cgroup", "0::/sophia-pull/u1000/owner/session\n")
        || getrlimit(RLIMIT_MEMLOCK, &limit) || limit.rlim_max != LOCK)
        goto refused;
    for (unsigned j = 0; j < COUNT; ++j) {
        const struct policy *g = &groups[j];
        if (!check(g->path, g->memory_mib, g->tasks, g->migration)) goto refused;
        if (!strcmp(g->path, INTAKE)
            && (!number("pids.peak", 0) || !number("memory.peak", 0)))
            goto refused;
        for (unsigned i = 1; i <= g->leaves; ++i) {
            char path[PATH_MAX];
            leaf_path(path, g, i);
            if (!check(path, g->leaf_mib, g->leaf_tasks, true)
                || !number("pids.peak", 0) || !number("memory.peak", 0))
                goto refused;
        }
    }
    limit.rlim_cur = LOCK;
    if (fchdir(cwd) || setrlimit(RLIMIT_MEMLOCK, &limit)
        || setenv("SOPHIA_NATIVE_CGROUP_ROOT", NATIVE, 1)
        || setenv("SOPHIA_INTAKE_CGROUP_ROOT", INTAKE, 1)
        || setenv("SOPHIA_SHELL_CGROUP_ROOT", SHELL, 1))
        goto refused;
    execv(SESSION, argv + 1);
refused:
    fputs("pull-login: missing or invalid Session launch scope\n", stderr);
    return 126;
}
