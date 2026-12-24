CC ?= cc
CFLAGS ?= -O2 -Wall -Wextra -Werror
BUILD := build
COMMON := common/fill.c common/fill.h common/journal.h
WL_GEN := wl-panel/gen/wlr-layer-shell.c wl-panel/gen/presentation-time.c wl-panel/gen/xdg-shell.c
X_PKGS := x11 xext x11-xcb xcb xcb-present xcb-shm xcb-xfixes

all: $(BUILD)/wl-panel $(BUILD)/wl-app $(BUILD)/x-panel $(BUILD)/fill-parity

$(BUILD):
	mkdir -p $@

$(BUILD)/wl-panel: wl-panel/wl-panel.c wl-panel/output.h $(COMMON) $(WL_GEN) | $(BUILD)
	$(CC) $(CFLAGS) -std=c11 -Icommon -o $@ $< common/fill.c $(WL_GEN) $$(pkg-config --cflags --libs wayland-client) -lm

$(BUILD)/wl-app: wl-app/wl-app.c wl-panel/output.h $(COMMON) wl-panel/gen/presentation-time.c wl-panel/gen/xdg-shell.c | $(BUILD)
	$(CC) $(CFLAGS) -std=c11 -Icommon -Iwl-panel -o $@ $< common/fill.c wl-panel/gen/presentation-time.c wl-panel/gen/xdg-shell.c $$(pkg-config --cflags --libs wayland-client)

# Protocol smoke only: skips the presentation clock assertion.
$(BUILD)/wl-app-smoke: wl-app/wl-app.c wl-panel/output.h $(COMMON) wl-panel/gen/presentation-time.c wl-panel/gen/xdg-shell.c | $(BUILD)
	$(CC) $(CFLAGS) -DWL_APP_SMOKE -std=c11 -Icommon -Iwl-panel -o $@ $< common/fill.c wl-panel/gen/presentation-time.c wl-panel/gen/xdg-shell.c $$(pkg-config --cflags --libs wayland-client)

$(BUILD)/x-panel: x-panel/x-panel.c $(COMMON) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ $< common/fill.c $$(pkg-config --cflags --libs $(X_PKGS))

$(BUILD)/fill-parity: test/fill_parity.c $(COMMON) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ $< common/fill.c

$(BUILD)/x-events: test/x_events.c x-panel/x-panel.c $(COMMON) | $(BUILD)
	$(CC) $(CFLAGS) -o $@ $< common/fill.c $$(pkg-config --cflags --libs $(X_PKGS))

$(BUILD)/headless-output.h: test/wlr-output-management-unstable-v1.xml | $(BUILD)
	wayland-scanner client-header $< $@

$(BUILD)/headless-output.c: test/wlr-output-management-unstable-v1.xml | $(BUILD)
	wayland-scanner private-code $< $@

$(BUILD)/headless-output: test/headless_output.c $(BUILD)/headless-output.h $(BUILD)/headless-output.c
	$(CC) $(CFLAGS) -I$(BUILD) -o $@ $< $(BUILD)/headless-output.c $$(pkg-config --cflags --libs wayland-client)

.PHONY: all
