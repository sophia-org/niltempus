/* The only entry and Session of the disposable guest. No real login. */
#define _GNU_SOURCE
#include "policy.h"
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/utsname.h>
#include <sys/wait.h>

#define CHECK(x) do { if (!(x)) { \
    dprintf(2, "login6 fail line=%d errno=%d %s\n", __LINE__, errno, #x); \
    if (getpid() == 1) reboot(RB_POWER_OFF); \
    _exit(70); } } while (0)

static void put(const char *path, const char *value)
{
    int fd = open(path, O_WRONLY | O_CLOEXEC);
    CHECK(fd >= 0 && write(fd, value, strlen(value)) == (ssize_t)strlen(value));
    CHECK(!close(fd));
}

static void exited(pid_t child, int code)
{
    int status;
    CHECK(waitpid(child, &status, 0) == child && WIFEXITED(status)
          && WEXITSTATUS(status) == code);
}

static void run(int code, bool extra)
{
    pid_t child = fork();
    CHECK(child >= 0);
    if (!child) {
        /* The login sets its own locale, independent of the caller. */
        CHECK(!setenv("LANG", "C", 1) && !setenv("LC_ALL", "C", 1));
        CHECK(!setenv("LC_COLLATE", "en_US.UTF-8", 1));
        execl("/login", "/login", extra ? "/untrusted" : NULL, NULL);
        _exit(70);
    }
    exited(child, code);
}

static void migrate(const char *leaf, const char *membership)
{
    int gate[2];
    CHECK(pipe(gate) == 0);
    pid_t child = fork();
    CHECK(child >= 0);
    if (!child) {
        char byte;
        CHECK(read(gate[0], &byte, 1) == 1);
        CHECK(line_is("/proc/self/cgroup", membership));
        _exit(0);
    }
    char pid[32];
    snprintf(pid, sizeof pid, "%d", child);
    put(leaf, pid);
    CHECK(write(gate[1], "x", 1) == 1);
    exited(child, 0);
    close(gate[0]);
    close(gate[1]);
}

static void session(void)
{
    struct rlimit lock;
    CHECK(!getrlimit(RLIMIT_MEMLOCK, &lock) && lock.rlim_cur == 1280UL * MIB
          && lock.rlim_max == lock.rlim_cur);
    CHECK(getenv("SOPHIA_NATIVE_CGROUP_ROOT") &&
          !strcmp(getenv("SOPHIA_NATIVE_CGROUP_ROOT"), NATIVE));
    CHECK(getenv("SOPHIA_SHELL_CGROUP_ROOT") &&
          !strcmp(getenv("SOPHIA_SHELL_CGROUP_ROOT"), SHELL));
    CHECK(access(SHELL "/p1/memory.max", W_OK) && access(NATIVE "/p64/pids.max", W_OK));
    CHECK(getenv("SOPHIA_INTAKE_CGROUP_ROOT") &&
          !strcmp(getenv("SOPHIA_INTAKE_CGROUP_ROOT"), INTAKE));
    CHECK(!access(OWNER "/cgroup.procs", W_OK) && !access(INTAKE "/cgroup.procs", W_OK));
    CHECK(access(SESSION_GROUP "/cgroup.procs", W_OK) && access(BASE "/cgroup.procs", W_OK));
    CHECK(access(OWNER "/cgroup.subtree_control", W_OK) && access(INTAKE "/cgroup.kill", W_OK));
    CHECK(access(INTAKE "/memory.max", W_OK) && access(SESSION_GROUP "/pids.max", W_OK));
    CHECK(line_is(OWNER "/memory.max", "4294967296\n") && line_is(OWNER "/pids.max", "2048\n"));
    CHECK(line_is(SESSION_GROUP "/memory.max", "3221225472\n"));
    CHECK(line_is(SESSION_GROUP "/pids.max", "1536\n"));
    CHECK(line_is(INTAKE "/memory.max", "1073741824\n") && line_is(INTAKE "/pids.max", "512\n"));
    CHECK(line_is(INTAKE "/memory.high", "max\n") && line_is(INTAKE "/memory.swap.max", "0\n"));
    CHECK(line_is(SESSION_GROUP "/memory.high", "max\n") && line_is(SESSION_GROUP "/memory.swap.max", "0\n"));
    pid_t helper = fork();
    CHECK(helper >= 0);
    if (!helper) {
        put(INTAKE "/cgroup.procs", "0");
        CHECK(line_is("/proc/self/cgroup", "0::/sophia-pull/u1000/owner/intake\n"));
        _exit(0);
    }
    exited(helper, 0);
    CHECK(line_is("/proc/self/cgroup", "0::/sophia-pull/u1000/owner/session\n"));
    CHECK(line_is(INTAKE "/pids.peak", "1\n"));
    CHECK(access(SHELL "/p33", F_OK) && access(NATIVE "/p65", F_OK));
    CHECK(line_is(SHELL "/p32/pids.max", "24\n"));
    CHECK(line_is(NATIVE "/p64/memory.max", "268435456\n"));
    size_t bytes = 3 * 2 * 4 * MIB;
    void *buf = mmap(NULL, bytes, PROT_READ|PROT_WRITE, MAP_ANONYMOUS|MAP_PRIVATE, -1, 0);
    CHECK(buf != MAP_FAILED && !mlock(buf, bytes) && !munmap(buf, bytes));
    migrate(NATIVE "/p64/cgroup.procs", "0::/sophia-pull/u1000/native/p64\n");
    migrate(SHELL "/p32/cgroup.procs", "0::/sophia-pull/u1000/shell/p32\n");
    if (!access("/residual", F_OK)) {
        pid_t child = fork();
        CHECK(child >= 0);
        if (!child) for (;;) pause();
    }
}

static void entry(void)
{
    CHECK(!getenv("SOPHIA_NATIVE_CGROUP_ROOT") && !getenv("SOPHIA_SHELL_CGROUP_ROOT"));
    CHECK(!setenv("SOPHIA_NATIVE_CGROUP_ROOT", "/forged", 1));
    CHECK(!setenv("SOPHIA_SHELL_CGROUP_ROOT", "/forged", 1));
    CHECK(!getenv("SOPHIA_INTAKE_CGROUP_ROOT"));
    CHECK(!setenv("SOPHIA_INTAKE_CGROUP_ROOT", "/forged", 1));
    for (int i = 0; i < 4; i++) {
        const char *procs = i == 2 ? OWNER "/cgroup.procs" : INTAKE "/cgroup.procs";
        if (i >= 2) CHECK(!chmod(procs, 0400));
        pid_t child = fork();
        CHECK(child >= 0);
        if (!child) {
            struct rlimit lock = {LOCK - 1, LOCK - 1};
            if (i == 1) CHECK(!setrlimit(RLIMIT_MEMLOCK, &lock));
            execl("/verify", "/verify", i ? SESSION : ENTRY, "session", "run", NULL);
            _exit(70);
        }
        exited(child, 126);
        if (i >= 2) CHECK(!chmod(procs, 0644));
    }
    execl("/verify", "/verify", SESSION, "session", "run", NULL);
    _exit(70);
}

int main(int argc, char **argv)
{
    if (getpid() != 1) {
        CHECK(getuid() == USER_ID && geteuid() == USER_ID && getgid() == USER_ID);
        CHECK(line_is("/proc/self/cgroup", "0::/sophia-pull/u1000/owner/session\n"));
        CHECK(getenv("LANG") && !strcmp(getenv("LANG"), "en_US.UTF-8"));
        CHECK(getenv("LC_COLLATE") && !strcmp(getenv("LC_COLLATE"), "C"));
        CHECK(!getenv("LC_ALL"));
        if (!strcmp(argv[0], ENTRY) && argc == 1) entry();
        CHECK(!strcmp(argv[0], SESSION) && argc == 3);
        session();
        return 0;
    }
    CHECK(!mount("proc", "/proc", "proc", 0, NULL));
    FILE *file = fopen("/proc/cmdline", "r");
    char cmd[512];
    CHECK(file && fgets(cmd, sizeof cmd, file) && !fclose(file));
    CHECK(strstr(cmd, "sophia.t461=disposable"));
    struct utsname host;
    CHECK(!uname(&host) && !strcmp(host.release, "6.18.71_1"));
    CHECK(!mount("none", "/sys/fs/cgroup", "cgroup2", 0, NULL));
    struct rlimit before, after;
    CHECK(!getrlimit(RLIMIT_MEMLOCK, &before));
    CHECK(!setenv("SOPHIA_NATIVE_CGROUP_ROOT", "/arbitrary", 1));
    run(125, false);
    put("/sys/fs/cgroup/cgroup.subtree_control", "+memory +pids");
    CHECK(!mkdir(BASE, 0755));
    run(125, false);
    CHECK(access(LOGIN, F_OK) && errno == ENOENT);
    put(BASE "/cgroup.subtree_control", "+memory +pids");
    CHECK(!chown(BASE "/cgroup.procs", USER_ID, 0));
    run(125, false);
    CHECK(!chown(BASE "/cgroup.procs", 0, 0));
    CHECK(!chmod(BASE "/memory.max", 0666));
    run(125, false);
    CHECK(!chmod(BASE "/memory.max", 0644));
    CHECK(!mkdir(LOGIN, 0755));
    run(125, false);
    CHECK(!rmdir(LOGIN));
    run(125, true);
    run(0, false);
    CHECK(access(LOGIN, F_OK) && errno == ENOENT);
    CHECK(!mkdir("/residual", 0755));
    run(125, false);
    int status;
    CHECK(waitpid(-1, &status, WNOHANG) < 0 && errno == ECHILD);
    CHECK(access(LOGIN, F_OK) && errno == ENOENT);
    CHECK(!getrlimit(RLIMIT_MEMLOCK, &after) &&
          before.rlim_cur == after.rlim_cur && before.rlim_max == after.rlim_max);
    dprintf(1, "login6 PASS absent disabled writable stale argv short split delegation migration lock disposal residual\n");
    reboot(RB_POWER_OFF);
    return 70;
}
