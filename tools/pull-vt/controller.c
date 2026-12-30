/* Read-only polkit query for the matched Void login. No user arguments.
 * Only elogind can assign the controller unique name for this login.
 * A name, UID or placement in the Session cgroup alone is insufficient. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <systemd/sd-bus.h>
#include <systemd/sd-login.h>
#include <unistd.h>

enum { owner = 1000, vt = 7 };
static const char digits[] = "0123456789";

static bool exact(const char *path, const char *expected)
{
    FILE *f = fopen(path, "re");
    if (!f) return false;
    char line[128];
    bool ok = fgets(line, sizeof line, f) && !strcmp(line, expected)
        && fgetc(f) == EOF && !ferror(f);
    fclose(f);
    return ok;
}

static bool active(const char *id)
{
    uid_t uid;
    unsigned number;
    char *current = NULL, *service = NULL, *tty = NULL, *class = NULL;
    bool ok = sd_seat_get_active("seat0", &current, &uid) >= 0
        && uid == owner && !strcmp(id, current)
        && sd_session_get_uid(id, &uid) >= 0 && uid == owner
        && sd_session_is_active(id) > 0 && sd_session_is_remote(id) == 0
        && sd_session_get_vt(id, &number) >= 0 && number == vt
        && sd_session_get_tty(id, &tty) >= 0 && !strcmp(tty, "tty7")
        && sd_session_get_class(id, &class) >= 0 && !strcmp(class, "user")
        && sd_session_get_service(id, &service) >= 0 && !strcmp(service, "greetd")
        && exact("/sys/class/tty/tty0/active", "tty7\n");
    free(current);
    free(service);
    free(tty);
    free(class);
    return ok;
}

static bool controller(FILE *f, char name[64])
{
    bool found = false;
    char line[1024];
    while (fgets(line, sizeof line, f)) {
        char *end = strchr(line, '\n');
        if (!end) return false;
        *end = 0;
        if (strncmp(line, "CONTROLLER=", 11)) continue;
        const char *p = line + 11;
        if (found || strncmp(p, ":1.", 3) || !p[3] || p[3 + strspn(p + 3, digits)]
            || strlen(p) >= 64) return false;
        strcpy(name, p);
        found = true;
    }
    return found && !ferror(f);
}

static bool read_controller(const char *id, char name[64])
{
    if (!*id || strlen(id) > 20 || id[strspn(id, digits)]) return false;
    char path[128];
    snprintf(path, sizeof path, "/run/systemd/sessions/%s", id);
    int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK);
    if (fd < 0) return false;
    struct stat s;
    FILE *f = fdopen(fd, "r");
    if (!f) { close(fd); return false; }
    bool ok = !fstat(fd, &s) && S_ISREG(s.st_mode) && s.st_uid == 0
        && !(s.st_mode & 022) && s.st_size <= 65536 && controller(f, name);
    fclose(f);
    return ok;
}

static bool seat_owner(pid_t *pid)
{
    uid_t uid;
    char *id = NULL;
    char name[64], check[64], path[96];
    sd_bus *bus = NULL;
    sd_bus_creds *creds = NULL;
    bool ok = sd_seat_get_active("seat0", &id, &uid) >= 0 && uid == owner
        && active(id) && read_controller(id, name)
        && sd_bus_open_system(&bus) >= 0
        && sd_bus_set_method_call_timeout(bus, 1000000) >= 0
        && sd_bus_get_name_creds(bus, name, SD_BUS_CREDS_PID | SD_BUS_CREDS_EUID, &creds) >= 0
        && sd_bus_creds_get_euid(creds, &uid) >= 0 && uid == owner
        && sd_bus_creds_get_pid(creds, pid) >= 0 && *pid > 1;
    if (ok) {
        snprintf(path, sizeof path, "/proc/%d/cgroup", *pid);
        ok = exact(path, "0::/sophia-pull/u1000/owner/session\n")
            && read_controller(id, check) && !strcmp(check, name) && active(id);
    }
    sd_bus_creds_unref(creds);
    sd_bus_unref(bus);
    free(id);
    return ok;
}

int main(int argc, char **argv)
{
    (void)argv;
    alarm(2);
    pid_t pid;
    if (argc != 1 || !seat_owner(&pid)) return 1;
    printf("%d\n", pid);
    return 0;
}
