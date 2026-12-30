/* Trusted one-login parent, never setuid. No executable or path arguments. */
#define _GNU_SOURCE
#include "policy.h"
#include <grp.h>
#include <pwd.h>
#include <signal.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <time.h>
#ifndef DISPOSABLE_TEST
#include "seat.h"
static struct seat_pin login_seat;
#endif

static bool put(const char *file, const char *text)
{
    int fd = open(file, O_WRONLY | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return false;
    size_t n = strlen(text);
    ssize_t written = write(fd, text, n);
    return !close(fd) && written == (ssize_t)n;
}

static bool limit(const char *file, unsigned long value)
{
    char n[32];
    snprintf(n, sizeof n, "%lu\n", value);
    return put(file, n) && line_is(file, n);
}

static bool configure(const char *path, unsigned memory, unsigned tasks, bool subtree)
{
    return !chdir(path) && line_is("cgroup.type", "domain\n")
        && limit("memory.max", memory * MIB) && limit("memory.swap.max", 0)
        && limit("pids.max", tasks) && line_is("pids.current", "0\n")
        && line_is("memory.high", "max\n")
        && (!subtree || put("cgroup.subtree_control", "+memory +pids"));
}

static bool prepare(void)
{
    for (unsigned j = 0; j < COUNT; ++j) {
        const struct policy *g = &groups[j];
        if ((j && mkdir(g->path, 0755)) ||
            !configure(g->path, g->memory_mib, g->tasks, g->subtree))
            return false;
        for (unsigned i = 1; i <= g->leaves; ++i) {
            char leaf[PATH_MAX];
            leaf_path(leaf, g, i);
            if (mkdir(leaf, 0755) || !configure(leaf, g->leaf_mib, g->leaf_tasks, false)
                || chown("cgroup.procs", USER_ID, 0))
                return false;
        }
    }
    /* Migration checks both the target and the lowest common ancestor. */
    for (unsigned j = COUNT; j-- > 0;)
        if (groups[j].migration &&
            (chdir(groups[j].path) || chown("cgroup.procs", USER_ID, 0)))
            return false;
    return !chdir("/");
}

static bool empty(void)
{
    for (unsigned attempt = 0; attempt < 100; ++attempt) {
        /* pids.current includes dead tasks until release_task. */
        while (waitpid(-1, NULL, WNOHANG) > 0) {}
        FILE *f = fopen(LOGIN "/cgroup.events", "re");
        if (!f) return false;
        char line[128];
        bool drained = false;
        while (fgets(line, sizeof line, f))
            if (!strcmp(line, "populated 0\n")) drained = true;
        fclose(f);
        if (drained && (line_is(LOGIN "/pids.current", "0\n")
                        || (access(LOGIN "/pids.current", F_OK) && errno == ENOENT)))
            return true;
        usleep(10000);
    }
    return false;
}

static bool remove_group(const char *path)
{
    return !rmdir(path) || errno == ENOENT;
}

static bool dispose(void)
{
    /* Only our successful exclusive mkdir can reach here. Revoke migration
       before waiting. A forced drain is always a failed login receipt. */
    for (unsigned j = 0; j < COUNT; ++j) {
        if (!groups[j].migration) continue;
        if (chdir(groups[j].path)) {
            if (errno == ENOENT) continue; /* Partial setup. */
            return false;
        }
        if (chown("cgroup.procs", 0, 0) || chmod("cgroup.procs", 0644)) return false;
    }
    if (chdir("/")) return false;
    bool clean = empty();
    if (!clean && (!put(LOGIN "/cgroup.kill", "1") || !empty())) return false;
    for (unsigned j = COUNT; j-- > 0;) {
        const struct policy *g = &groups[j];
        for (unsigned i = 1; i <= g->leaves; ++i) {
            char leaf[PATH_MAX];
            leaf_path(leaf, g, i);
            if (!remove_group(leaf)) return false;
        }
        if (!remove_group(g->path)) return false;
    }
    return clean;
}

static void launch(pid_t parent, const sigset_t *mask)
{
    if (sigprocmask(SIG_SETMASK, mask, NULL)) _exit(125);
    struct rlimit lock;
    if (!put(SESSION_GROUP "/cgroup.procs", "0") || getrlimit(RLIMIT_MEMLOCK, &lock))
        _exit(125);
    if (lock.rlim_cur > LOCK) lock.rlim_cur = LOCK;
    lock.rlim_max = LOCK;
    if (setrlimit(RLIMIT_MEMLOCK, &lock) || close_range(3, ~0U, 0)) _exit(125);
#ifdef DISPOSABLE_TEST
    if (setgroups(0, NULL) || setgid(USER_ID)) _exit(125);
#else
    struct passwd *user = getpwnam("niltempus");
    if (!user || user->pw_uid != USER_ID || user->pw_gid == 0 ||
        strcmp(user->pw_dir, "/home/niltempus")) _exit(125);
    gid_t gid = user->pw_gid;
    if (initgroups("niltempus", gid) || setgid(gid)) _exit(125);
#endif
    if (setuid(USER_ID) || getuid() != USER_ID || geteuid() != USER_ID
        || prctl(PR_SET_PDEATHSIG, SIGKILL) || getppid() != parent
        || chdir("/home/niltempus")) _exit(125);
#ifndef DISPOSABLE_TEST
    if (!still_pinned(&login_seat, current_vt())) _exit(125);
#endif
    char *const args[] = {ENTRY, NULL};
    char *const env[] = {"PATH=/usr/bin:/bin", "HOME=/home/niltempus",
        "USER=niltempus", "LOGNAME=niltempus", "XDG_RUNTIME_DIR=/run/user/1000",
#ifndef DISPOSABLE_TEST
        login_seat.session, login_seat.number, "XDG_SEAT=seat0", "LIBSEAT_BACKEND=logind",
#endif
        "LANG=en_US.UTF-8", "LC_COLLATE=C", "TERM=linux", NULL};
    execve(ENTRY, args, env);
    _exit(126);
}

int main(int argc, char **argv)
{
    (void)argv;
    if (argc != 1 || getuid() || geteuid() || getgid() || getegid()) return 125;
#ifndef DISPOSABLE_TEST
    /* A superseded login may remain installed for rollback. Only the
       selected release may prepare a new session. */
    char current[PATH_MAX];
    if (!realpath("/opt/sophia-niltempus-desktop/current", current) ||
        strcmp(current, RELEASE_DIR) || !pin_login(&login_seat, current_vt()))
        return 125;
#endif
    if (clearenv() || !canonical(ENTRY) || !canonical(SESSION) || !delegated())
        return 125;
    umask(022);
    sigset_t events, previous;
    sigemptyset(&events);
    sigaddset(&events, SIGCHLD);
    sigaddset(&events, SIGINT);
    sigaddset(&events, SIGTERM);
    sigaddset(&events, SIGHUP);
    if (prctl(PR_SET_CHILD_SUBREAPER, 1) || signal(SIGCHLD, SIG_DFL) == SIG_ERR
        || sigprocmask(SIG_BLOCK, &events, &previous) || mkdir(LOGIN, 0755))
        return 125;
    int result = 125;
    if (prepare()) {
        pid_t parent = getpid(), child = fork();
        if (!child) launch(parent, &previous);
        if (child > 0) {
            for (;;) {
                int status, signo;
                if (sigwait(&events, &signo) || signo != SIGCHLD) {
                    /* Still our unreaped child. Never signal a recycled PID. */
                    kill(child, SIGKILL);
                    while (waitpid(child, &status, 0) < 0 && errno == EINTR) {}
                    break;
                }
                pid_t done;
                do {
                    done = waitpid(-1, &status, WNOHANG);
                } while (done > 0 && done != child);
                if (!done || (done < 0 && errno == EINTR)) continue;
                if (done == child && WIFEXITED(status)) result = WEXITSTATUS(status);
                break;
            }
        }
    }
    if (!dispose()) return 125;
    return result;
}
