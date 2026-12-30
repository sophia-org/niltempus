/* Pin the original login before cgroup migration changes PID lookup. */
#pragma once
#include <linux/major.h>
#include <linux/vt.h>
#include <sys/ioctl.h>
#include <sys/sysmacros.h>
#include <systemd/sd-login.h>
#include <termios.h>

struct seat_pin {
    unsigned vt;
    char session[64];
    char number[24];
};

static unsigned vt_number(const struct stat *st, unsigned active, pid_t foreground, pid_t group)
{
    unsigned n = minor(st->st_rdev);
    if (!S_ISCHR(st->st_mode) || major(st->st_rdev) != TTY_MAJOR ||
        n < MIN_NR_CONSOLES || n > MAX_NR_CONSOLES || active != n ||
        foreground <= 0 || foreground != group)
        return 0;
    return n;
}

static inline unsigned current_vt(void)
{
    struct stat st;
    struct vt_stat state;
    if (fstat(STDIN_FILENO, &st) || ioctl(STDIN_FILENO, VT_GETSTATE, &state))
        return 0;
    /* tcgetpgrp also requires our controlling terminal. */
    return vt_number(&st, state.v_active, tcgetpgrp(STDIN_FILENO), getpgrp());
}

static bool unique_active(const char *id)
{
    char **list = NULL;
    int n = sd_seat_get_sessions("seat0", &list, NULL, NULL);
    if (n < 0) return false;
    int matches = 0;
    bool ok = n > 0;
    for (int i = 0; i < n; ++i) {
        int active = sd_session_is_active(list[i]);
        bool selected = !strcmp(list[i], id);
        if (selected) ++matches;
        if (active < 0 || (active > 0) != selected) ok = false;
        free(list[i]);
    }
    free(list);
    return ok && matches == 1;
}

static bool matches_seat(const char *id, unsigned vt)
{
    char expected[16], *tty = NULL, *seat = NULL, *class = NULL, *active = NULL;
    unsigned number;
    uid_t uid, owner;
    snprintf(expected, sizeof expected, "tty%u", vt);
    bool ok = vt && sd_seat_can_tty("seat0") > 0 &&
        sd_session_get_uid(id, &uid) >= 0 && uid == USER_ID &&
        sd_session_is_remote(id) == 0 &&
        sd_session_get_class(id, &class) >= 0 && !strcmp(class, "user") &&
        sd_session_get_seat(id, &seat) >= 0 && !strcmp(seat, "seat0") &&
        sd_session_get_vt(id, &number) >= 0 && number == vt &&
        sd_session_get_tty(id, &tty) >= 0 && !strcmp(tty, expected) &&
        unique_active(id) && sd_seat_get_active("seat0", &active, &owner) >= 0 &&
        owner == USER_ID && !strcmp(active, id);
    free(active);
    free(tty);
    free(seat);
    free(class);
    return ok;
}

static bool pin_login(struct seat_pin *pin, unsigned vt)
{
    char *id = NULL;
    if (!vt || sd_pid_get_session(getpid(), &id) < 0) return false;
    const char *allowed = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-";
    bool ok = *id && !id[strspn(id, allowed)] && matches_seat(id, vt);
    if (ok) {
        pin->vt = vt;
        int size = snprintf(pin->session, sizeof pin->session, "XDG_SESSION_ID=%s", id);
        ok = size > 0 && (size_t)size < sizeof pin->session;
        snprintf(pin->number, sizeof pin->number, "XDG_VTNR=%u", vt);
    }
    free(id);
    return ok;
}

static bool still_pinned(const struct seat_pin *pin, unsigned vt)
{
    return vt && vt == pin->vt && matches_seat(pin->session + strlen("XDG_SESSION_ID="), vt);
}
