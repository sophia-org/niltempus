/* wl-app: external-bar Wayland reference application window.
 *
 * An xdg_toplevel on wl_shm at an application size, for the t379
 * measurement method (Sophia docs/notes/plans/wkiixyrn, "Measurement
 * method, frozen 2026-12-24"). It shares fill.c, journal.h and output.h
 * with wl-panel, so the fill and the journal are the same work and format.
 *
 * Buffers are a fixed pool reused under release events (lifecycle=reuse).
 * Workloads:
 *   fresh  full fill and full damage, paced by frame callbacks
 *   small  one 64x64 fill and damage per frame, paced by frame callbacks
 *   over   full fill on an absolute timer of --interval-us, not gated by
 *          frame callbacks; a frame the compositor discards keeps
 *          presented_ns = -1
 *   idle   one frame, then a hold without dispatching
 *
 * The run is refused when the compositor configures any size but the one
 * requested, or presents on a clock other than CLOCK_MONOTONIC.
 *
 * Usage: wl-app JOURNAL --size WxH [--frames N] [--warmup U] [--buffers B]
 *        [--output NAME] [--fullscreen] [--workload fresh|small|over|idle]
 *        [--interval-us N] [--idle-sec S]
 * Compile-only artifact; a native run needs its own authorization.
 *
 * Built with -DWL_APP_SMOKE the clock assertion is skipped so a headless
 * compositor on another clock can exercise the protocol. Such a journal
 * names its arm wl-app-smoke and is never performance evidence.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <wayland-client.h>

#include "fill.h"
#include "gen/presentation-time.h"
#include "gen/xdg-shell.h"
#include "journal.h"

#define MAX_BUFFERS 8u
#define SMALL 64u

static unsigned app_w, app_h;
/* output.h checks the selected output against these. */
#define PANEL_W app_w
#define PANEL_H app_h

struct slot {
    struct wl_buffer *buffer;
    uint8_t *data;
    bool busy;
};

static struct wl_display *display;
static struct wl_compositor *compositor;
static struct wl_shm *shm;
static struct xdg_wm_base *wm_base;
static struct wp_presentation *presentation;
static uint32_t presentation_clock;
static bool clock_seen, configured;
static struct wl_surface *surface;
static struct slot slots[MAX_BUFFERS];

static unsigned opt_frames = 2000, opt_warmup = 120, opt_buffers = 3;
static unsigned opt_interval_us, opt_idle_sec = 60;
static bool opt_fullscreen;
enum workload { WL_FRESH, WL_SMALL, WL_OVER, WL_IDLE };
static enum workload opt_workload = WL_FRESH;

static void die(const char *what) {
    fprintf(stderr, "wl-app: %s\n", what);
    exit(2);
}

#include "../wl-panel/output.h"

static void presentation_clock_id(void *d, struct wp_presentation *p, uint32_t id) {
    (void)d; (void)p;
    presentation_clock = id;
    clock_seen = true;
}
static const struct wp_presentation_listener presentation_listener = {
    .clock_id = presentation_clock_id,
};

static void wm_ping(void *d, struct xdg_wm_base *b, uint32_t serial) {
    (void)d;
    xdg_wm_base_pong(b, serial);
}
static const struct xdg_wm_base_listener wm_listener = {.ping = wm_ping};

static void registry_global(void *d, struct wl_registry *r, uint32_t name,
                            const char *interface, uint32_t version) {
    (void)d;
    if (!strcmp(interface, wl_output_interface.name))
        output_bind(r, name, version);
    else if (!strcmp(interface, wl_compositor_interface.name)) {
        if (version < 4) die("wl_compositor version 4 unavailable");
        compositor = wl_registry_bind(r, name, &wl_compositor_interface, 4);
    } else if (!strcmp(interface, wl_shm_interface.name))
        shm = wl_registry_bind(r, name, &wl_shm_interface, 1);
    else if (!strcmp(interface, xdg_wm_base_interface.name)) {
        wm_base = wl_registry_bind(r, name, &xdg_wm_base_interface, 1);
        xdg_wm_base_add_listener(wm_base, &wm_listener, NULL);
    } else if (!strcmp(interface, wp_presentation_interface.name)) {
        presentation = wl_registry_bind(r, name, &wp_presentation_interface, 1);
        wp_presentation_add_listener(presentation, &presentation_listener, NULL);
    }
}
static void registry_remove(void *d, struct wl_registry *r, uint32_t n) {
    (void)d; (void)r;
    if (selected_output && n == selected_output->global) die("selected output removed");
}
static const struct wl_registry_listener registry_listener = {
    .global = registry_global, .global_remove = registry_remove,
};

/* ---------- toplevel ---------- */

static void toplevel_configure(void *d, struct xdg_toplevel *t, int32_t w,
                               int32_t h, struct wl_array *states) {
    (void)d; (void)t; (void)states;
    /* Zero leaves the size to the client. Anything else must be the
     * requested size: an unmatched run is inconclusive, so it never starts. */
    if ((w && (unsigned)w != app_w) || (h && (unsigned)h != app_h))
        die("configured size differs from the requested size");
}
static void toplevel_close(void *d, struct xdg_toplevel *t) {
    (void)d; (void)t;
    die("toplevel closed by compositor");
}
static const struct xdg_toplevel_listener toplevel_listener = {
    .configure = toplevel_configure, .close = toplevel_close,
};

static void xdg_surface_configure(void *d, struct xdg_surface *s, uint32_t serial) {
    (void)d;
    xdg_surface_ack_configure(s, serial);
    configured = true;
}
static const struct xdg_surface_listener xdg_surface_listener = {
    .configure = xdg_surface_configure,
};

static void buffer_release(void *data, struct wl_buffer *b) {
    (void)b;
    ((struct slot *)data)->busy = false;
}
static const struct wl_buffer_listener buffer_listener = {.release = buffer_release};

static void window_init(void) {
    size_t stride = (size_t)app_w * 4, size = stride * app_h;
    surface = wl_compositor_create_surface(compositor);
    struct xdg_surface *xs = xdg_wm_base_get_xdg_surface(wm_base, surface);
    xdg_surface_add_listener(xs, &xdg_surface_listener, NULL);
    struct xdg_toplevel *top = xdg_surface_get_toplevel(xs);
    xdg_toplevel_add_listener(top, &toplevel_listener, NULL);
    xdg_toplevel_set_title(top, "external-bar-app");
    xdg_toplevel_set_app_id(top, "external-bar-app");
    if (opt_fullscreen)
        xdg_toplevel_set_fullscreen(top, selected_output->object);
    wl_surface_commit(surface);
    while (!configured)
        if (wl_display_dispatch(display) < 0)
            die("dispatch while waiting for configure");

    int fd = memfd_create("wl-app", MFD_ALLOW_SEALING | MFD_CLOEXEC);
    if (fd < 0 || ftruncate(fd, (off_t)(size * opt_buffers)) < 0)
        die("memfd setup");
    if (fcntl(fd, F_ADD_SEALS, F_SEAL_SHRINK | F_SEAL_GROW) < 0)
        die("memfd seals");
    uint8_t *map = mmap(NULL, size * opt_buffers, PROT_READ | PROT_WRITE,
                        MAP_SHARED, fd, 0);
    if (map == MAP_FAILED)
        die("mmap pool");
    struct wl_shm_pool *pool = wl_shm_create_pool(shm, fd, (int32_t)(size * opt_buffers));
    close(fd);
    for (unsigned i = 0; i < opt_buffers; i++) {
        slots[i].data = map + size * i;
        slots[i].buffer = wl_shm_pool_create_buffer(
            pool, (int32_t)(size * i), (int32_t)app_w, (int32_t)app_h,
            (int32_t)stride, WL_SHM_FORMAT_ARGB8888);
        wl_buffer_add_listener(slots[i].buffer, &buffer_listener, &slots[i]);
        /* The small workload changes one corner; the rest is drawn once. */
        if (opt_workload == WL_SMALL)
            fill_pixels(slots[i].data, size, 0);
    }
}

static struct slot *free_slot(void) {
    for (unsigned i = 0; i < opt_buffers; i++)
        if (!slots[i].busy)
            return &slots[i];
    return NULL;
}

/* ---------- per-frame feedback ---------- */

static void feedback_sync_output(void *d, struct wp_presentation_feedback *f,
                                 struct wl_output *o) {
    (void)d; (void)f;
    if (o != selected_output->object) die("feedback belongs to another output");
}
/* What the compositor claims for every counted presentation, and for any. */
static uint32_t flags_all = ~0u, flags_any;

static void feedback_presented(void *data, struct wp_presentation_feedback *f,
                               uint32_t sec_hi, uint32_t sec_lo, uint32_t nsec,
                               uint32_t refresh, uint32_t s_hi, uint32_t s_lo,
                               uint32_t flags) {
    (void)refresh; (void)s_hi; (void)s_lo;
    if (data) {
        *(int64_t *)data = (int64_t)(((((uint64_t)sec_hi << 32) | sec_lo) *
                                      1000000000ull) + nsec);
        flags_all &= flags;
        flags_any |= flags;
    }
    wp_presentation_feedback_destroy(f);
}
static void feedback_discarded(void *data, struct wp_presentation_feedback *f) {
    (void)data; /* presented stays -1: discarded is never renumbered */
    wp_presentation_feedback_destroy(f);
}
static const struct wp_presentation_feedback_listener feedback_listener = {
    .sync_output = feedback_sync_output,
    .presented = feedback_presented,
    .discarded = feedback_discarded,
};

static uint64_t callback_time;
static bool callback_done;
static void frame_done(void *d, struct wl_callback *cb, uint32_t ms) {
    (void)d; (void)ms;
    callback_time = mono_ns();
    callback_done = true;
    wl_callback_destroy(cb);
}
static const struct wl_callback_listener frame_listener = {.done = frame_done};

/* Fill, attach, damage and commit one generation. Returns the submit time. */
static uint64_t submit_frame(struct slot *slot, uint64_t generation,
                             int64_t *presented, bool want_callback) {
    if (opt_workload == WL_SMALL) {
        for (unsigned y = 0; y < SMALL; y++)
            fill_pixels(slot->data + (size_t)y * app_w * 4, SMALL * 4, generation);
        wl_surface_damage_buffer(surface, 0, 0, SMALL, SMALL);
    } else {
        fill_pixels(slot->data, (size_t)app_w * app_h * 4, generation);
        wl_surface_damage_buffer(surface, 0, 0, (int32_t)app_w, (int32_t)app_h);
    }
    slot->busy = true;
    wl_surface_attach(surface, slot->buffer, 0, 0);
    wp_presentation_feedback_add_listener(
        wp_presentation_feedback(presentation, surface), &feedback_listener,
        presented);
    if (want_callback) {
        wl_callback_add_listener(wl_surface_frame(surface), &frame_listener, NULL);
        callback_done = false;
    }
    uint64_t at = mono_ns();
    wl_surface_commit(surface);
    return at;
}

static void dispatch_for(uint64_t ns) {
    struct timespec ts = {.tv_sec = ns / 1000000000ull, .tv_nsec = ns % 1000000000ull};
    if (wl_display_dispatch_timeout(display, &ts) < 0)
        die("dispatch");
}

int main(int argc, char **argv) {
    if (argc < 2)
        die("usage: wl-app JOURNAL --size WxH [--frames N] [--warmup U] "
            "[--buffers B] [--output NAME] [--fullscreen] "
            "[--workload fresh|small|over|idle] [--interval-us N] [--idle-sec S]");
    const char *journal_path = argv[1];
    for (int i = 2; i < argc; i++) {
        const char *a = argv[i], *v = i + 1 < argc ? argv[i + 1] : NULL;
        if (!strcmp(a, "--fullscreen")) { opt_fullscreen = true; continue; }
        if (!v) die("unknown argument or missing value");
        i++;
        if (!strcmp(a, "--size")) {
            if (sscanf(v, "%ux%u", &app_w, &app_h) != 2) die("--size must be WxH");
        } else if (!strcmp(a, "--frames")) opt_frames = (unsigned)strtoul(v, NULL, 10);
        else if (!strcmp(a, "--warmup")) opt_warmup = (unsigned)strtoul(v, NULL, 10);
        else if (!strcmp(a, "--buffers")) opt_buffers = (unsigned)strtoul(v, NULL, 10);
        else if (!strcmp(a, "--interval-us")) opt_interval_us = (unsigned)strtoul(v, NULL, 10);
        else if (!strcmp(a, "--idle-sec")) opt_idle_sec = (unsigned)strtoul(v, NULL, 10);
        else if (!strcmp(a, "--output")) requested_output = v;
        else if (!strcmp(a, "--workload")) {
            if (!strcmp(v, "fresh")) opt_workload = WL_FRESH;
            else if (!strcmp(v, "small")) opt_workload = WL_SMALL;
            else if (!strcmp(v, "over")) opt_workload = WL_OVER;
            else if (!strcmp(v, "idle")) opt_workload = WL_IDLE;
            else die("--workload must be fresh, small, over or idle");
        } else die("unknown argument");
    }
    if (app_w < SMALL || app_h < SMALL || app_w > 16384 || app_h > 16384)
        die("--size is required, from 64x64 to 16384x16384");
    if (opt_buffers < 1 || opt_buffers > MAX_BUFFERS || opt_frames < 1)
        die("bad frames/buffers");
    if ((opt_workload == WL_OVER) != (opt_interval_us > 0))
        die("--interval-us is required for over and for nothing else");
    if (opt_workload == WL_IDLE && (!opt_idle_sec || opt_frames != 1 || opt_warmup != 0))
        die("idle requires --frames 1 --warmup 0 and positive --idle-sec");

    display = wl_display_connect(NULL);
    if (!display)
        die("no Wayland display");
    struct wl_registry *registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &registry_listener, NULL);
    if (wl_display_roundtrip(display) < 0 || wl_display_roundtrip(display) < 0)
        die("registry roundtrip");
    if (!compositor || !shm || !wm_base || !presentation)
        die("compositor lacks compositor/shm/xdg-shell/presentation");
    output_select();
#ifndef WL_APP_SMOKE
    if (!clock_seen || presentation_clock != CLOCK_MONOTONIC) {
        fprintf(stderr, "wl-app: presentation clock is not CLOCK_MONOTONIC; "
                        "refusing to record\n");
        return 2; /* no journal, no numbers */
    }
#endif

    FILE *journal = fopen(journal_path, "w");
    if (!journal)
        die("open journal");
    fprintf(journal, "# output name=%s width=%d height=%d scale=%d\n",
            selected_output->name, selected_output->width,
            selected_output->height, selected_output->scale);
    fprintf(journal, "# app fullscreen=%d interval_us=%u\n", opt_fullscreen,
            opt_interval_us);
#ifdef WL_APP_SMOKE
    const char *arm = "wl-app-smoke";
    const char *clock_note = "wp_presentation unchecked, protocol smoke only";
    fprintf(journal, "# smoke clock_id=%u unchecked: never performance evidence\n",
            presentation_clock);
#else
    const char *arm = "wl-app";
    const char *clock_note = "wp_presentation clock_id asserted CLOCK_MONOTONIC "
                        "(id=1), recorded as-is, not converted";
#endif
    journal_header(journal, arm, app_w, app_h, opt_buffers, opt_frames,
                   opt_warmup, 0, 0, 0, "reuse",
                   opt_workload == WL_IDLE    ? "idle"
                   : opt_workload == WL_SMALL ? "small"
                   : opt_workload == WL_OVER  ? "over"
                                              : "fresh",
                   0, (opt_interval_us + 999) / 1000,
                   opt_workload == WL_SMALL ? "64x64+0+0" : "full",
                   opt_workload == WL_IDLE ? opt_idle_sec : 0,
                   clock_note);
    window_init();

    unsigned total = opt_warmup + opt_frames;
    int64_t *presented = calloc(opt_frames, sizeof(int64_t));
    uint64_t *fill_start = calloc(total + 1, sizeof(uint64_t));
    uint64_t *submit = calloc(total + 1, sizeof(uint64_t));
    int64_t *pace = calloc(total + 1, sizeof(int64_t));
    if (!presented || !fill_start || !submit || !pace)
        die("alloc");
    for (unsigned k = 0; k < opt_frames; k++)
        presented[k] = -1;

    if (opt_workload == WL_IDLE) {
        /* Present generation 1, anchor the hold on its presented time,
         * then sleep without dispatching: no callbacks, no timers. */
        uint64_t fs = mono_ns();
        uint64_t sm = submit_frame(free_slot(), 1, &presented[0], false);
        for (uint64_t until = mono_ns() + 5000000000ull;
             presented[0] < 0 && mono_ns() < until;)
            dispatch_for(100000000);
        journal_frame(journal, 1, fs, sm, presented[0], -1, "wp_presentation");
        if (presented[0] < 0) die("idle window never presented");
        fflush(journal); /* the sampler reads the first-presentation anchor */
        uint64_t end = (uint64_t)presented[0] + ((uint64_t)opt_idle_sec + 4) * 1000000000ull;
        struct timespec hold = {.tv_sec = end / 1000000000ull, .tv_nsec = end % 1000000000ull};
        int error;
        while ((error = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &hold, NULL)) == EINTR) {}
        if (error) die("idle hold failed");
    } else {
        uint64_t t0 = 0;
        callback_done = true;
        for (unsigned i = 1; i <= total; i++) {
            struct slot *slot;
            if (opt_workload == WL_OVER) {
                /* Absolute timer, no drift, not gated by frame callbacks:
                 * frame i is due at t0 + (i-1)*interval. A free buffer is
                 * still required; waiting for one shows as a late submit. */
                if (i == 1) t0 = mono_ns();
                uint64_t due = t0 + (uint64_t)(i - 1) * opt_interval_us * 1000ull;
                while (!(slot = free_slot()) || mono_ns() < due) {
                    uint64_t now = mono_ns();
                    dispatch_for(now < due ? due - now : 1000000);
                }
                pace[i] = (int64_t)due;
            } else {
                while (!(slot = free_slot()) || !callback_done)
                    if (wl_display_dispatch(display) < 0)
                        die("dispatch while pacing");
                pace[i] = i == 1 ? -1 : (int64_t)callback_time;
            }
            fill_start[i] = mono_ns();
            submit[i] = submit_frame(slot, i, /* generation includes warmup */
                                     i > opt_warmup ? &presented[i - opt_warmup - 1] : NULL,
                                     opt_workload != WL_OVER);
        }
        /* Drain presentations for up to 5s; the rest keep presented = -1. */
        for (uint64_t until = mono_ns() + 5000000000ull; mono_ns() < until;) {
            if (wl_display_roundtrip(display) < 0) break;
            unsigned got = 0;
            for (unsigned k = 0; k < opt_frames; k++)
                got += presented[k] >= 0;
            if (got == opt_frames) break;
            dispatch_for(100000000);
        }
        for (unsigned i = opt_warmup + 1; i <= total; i++)
            journal_frame(journal, i - opt_warmup, fill_start[i], submit[i],
                          presented[i - opt_warmup - 1], pace[i], "wp_presentation");
    }
    journal_footer_rusage(journal);
    fprintf(journal, "# pid %ld\n", (long)getpid());
    /* 1 vsync, 2 hardware clock, 4 hardware completion, 8 zero copy */
    fprintf(journal, "# presentation_flags all=0x%x any=0x%x\n",
            flags_any ? flags_all : 0u, flags_any);
    fprintf(journal, "# mode %s\n",
            opt_workload == WL_IDLE   ? "idle_hold"
            : opt_workload == WL_OVER ? "absolute_timer"
                                      : "frame_callback");
    fclose(journal);
    return 0;
}
