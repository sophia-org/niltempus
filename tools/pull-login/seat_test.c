/* In-memory sd-login replies. No system bus, actual tty or login lookup. */
#define _GNU_SOURCE
#include "policy.h"
#include "seat.h"
#include <assert.h>

static const char *own = "c19", *seat = "seat0", *tty = "tty3", *active = "c19";
static uid_t uid = USER_ID, owner = USER_ID;
static int local_active = 1, other_active, remote, count = 2;
static unsigned number = 3;
static const char *other = "c20", *class = "user";

static int reply(char **to, const char *value)
{
    if (!value) return -ENODATA;
    *to = strdup(value);
    assert(*to);
    return 0;
}

int sd_pid_get_session(pid_t pid, char **out)
{
    assert(pid == getpid());
    return reply(out, own);
}
int sd_seat_get_sessions(const char *name, char ***list, uid_t **uids, unsigned *n)
{
    assert(!strcmp(name, "seat0") && !uids && !n);
    if (count < 0) return count;
    *list = calloc(count + 1, sizeof(char *));
    assert(*list);
    if (count) reply(*list, "c19");
    if (count > 1) reply(*list + 1, other);
    return count;
}
int sd_seat_get_active(const char *name, char **id, uid_t *out)
{
    assert(!strcmp(name, "seat0"));
    *out = owner;
    return reply(id, active);
}
int sd_seat_can_tty(const char *name) { return !strcmp(name, "seat0"); }
int sd_session_get_uid(const char *id, uid_t *out) { assert(id); *out = uid; return 0; }
int sd_session_get_vt(const char *id, unsigned *out) { assert(id); *out = number; return 0; }
int sd_session_is_remote(const char *id) { assert(id); return remote; }
int sd_session_get_tty(const char *id, char **out) { assert(id); return reply(out, tty); }
int sd_session_get_seat(const char *id, char **out) { assert(id); return reply(out, seat); }
int sd_session_get_class(const char *id, char **out) { assert(id); return reply(out, class); }
int sd_session_is_active(const char *id)
{
    return !strcmp(id, "c19") ? local_active : other_active;
}

int main(void)
{
    struct stat st = {.st_mode = S_IFCHR, .st_rdev = makedev(4, 3)};
    assert(vt_number(&st, 3, 10, 10) == 3);
    assert(!vt_number(&st, 4, 10, 10));
    assert(!vt_number(&st, 3, 11, 10));
    assert(!vt_number(&st, 3, -1, 10));
    st.st_mode = S_IFREG;
    assert(!vt_number(&st, 3, 10, 10));
    st.st_mode = S_IFCHR;
    st.st_rdev = makedev(136, 3);
    assert(!vt_number(&st, 3, 10, 10));
    st.st_rdev = makedev(4, 0);
    assert(!vt_number(&st, 3, 10, 10));
    st.st_rdev = makedev(4, 64);
    assert(!vt_number(&st, 64, 10, 10));

    struct seat_pin pin = {0};
    assert(!setenv("XDG_SESSION_ID", "foreign", 1));
    assert(!pin_login(&pin, 0));
    assert(pin_login(&pin, 3));
    assert(!strcmp(pin.session, "XDG_SESSION_ID=c19"));
    assert(!strcmp(pin.number, "XDG_VTNR=3"));
    own = NULL;
    assert(!pin_login(&pin, 3));
    assert(still_pinned(&pin, 3));
    assert(!still_pinned(&pin, 4));
    active = "c20";
    assert(!still_pinned(&pin, 3));
    active = "c19";
    own = "c20";
    assert(!pin_login(&pin, 3));
    own = "c19";
#define REFUSE(field, bad) do { \
    __typeof__(field) saved = field; field = bad; \
    assert(!pin_login(&pin, 3)); field = saved; \
} while (0)
    REFUSE(uid, 1001);
    REFUSE(owner, 1001);
    REFUSE(seat, "seat1");
    REFUSE(tty, "pts/3");
    REFUSE(class, "greeter");
    REFUSE(number, 4);
    REFUSE(remote, 1);
    REFUSE(remote, -EIO);
    REFUSE(local_active, 0);
    REFUSE(local_active, -ENODATA);
    REFUSE(other_active, 1);
    REFUSE(other, "c19");
    REFUSE(count, 0);
    REFUSE(count, -EIO);
    REFUSE(active, NULL);
    REFUSE(own, "c19\n");
    assert(pin_login(&pin, 3) && still_pinned(&pin, 3));
    puts("seat PASS foreground VT, caller, active seat, uniqueness, changed handoff, forged environment");
}
