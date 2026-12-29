// CPU-only menu preview for the 640 x 360 virtual head. No launch authority.
#include "internal.h"
#include "renderers/sophia/fonts.h"
#include "renderers/sophia/input.h"
#include "renderers/sophia/raster.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <zlib.h>

static const char *const labels[] = {"Terminal", "Calculator", "Files", "Text Editor"};

static struct bm_menu *preview(void)
{
    static struct bm_renderer renderer;
    struct bm_menu *menu = calloc(1, sizeof *menu);
    if (!menu)
        return NULL;
    menu->renderer = &renderer;
    menu->key_binding = BM_KEY_BINDING_DEFAULT;
    menu->filter_item = bm_item_new(NULL);
    if (!menu->filter_item || !bm_menu_set_font(menu, "Inter 18") ||
        !bm_menu_set_title(menu, "  niltempus  "))
        goto fail;
    for (unsigned i = 0; i < BM_COLOR_LAST; ++i)
        if (!bm_menu_set_color(menu, i, NULL))
            goto fail;
    if (!bm_menu_set_color(menu, BM_COLOR_TITLE_BG, "#314c63") ||
        !bm_menu_set_color(menu, BM_COLOR_TITLE_FG, "#f1f5fc") ||
        !bm_menu_set_color(menu, BM_COLOR_FILTER_BG, "#18232f") ||
        !bm_menu_set_color(menu, BM_COLOR_CURSOR_BG, "#ffecb2") ||
        !bm_menu_set_color(menu, BM_COLOR_ITEM_BG, "#202f40") ||
        !bm_menu_set_color(menu, BM_COLOR_ALTERNATE_BG, "#202f40") ||
        !bm_menu_set_color(menu, BM_COLOR_ITEM_FG, "#f1f5fc") ||
        !bm_menu_set_color(menu, BM_COLOR_ALTERNATE_FG, "#f1f5fc") ||
        !bm_menu_set_color(menu, BM_COLOR_HIGHLIGHTED_BG, "#ffecb2") ||
        !bm_menu_set_color(menu, BM_COLOR_HIGHLIGHTED_FG, "#18232f"))
        goto fail;
    bm_menu_set_lines(menu, 4);
    bm_menu_set_line_height(menu, 72);
    for (size_t i = 0; i < sizeof labels / sizeof *labels; ++i) {
        struct bm_item *item = bm_item_new(labels[i]);
        if (!item || !bm_menu_add_item(menu, item)) {
            if (item) bm_item_free(item);
            goto fail;
        }
    }
    return menu;
fail:
    bm_menu_free(menu);
    return NULL;
}

static bool update(struct bm_menu *menu, const struct bm_sophia_pixels *pixels, const char *line)
{
    if (!strcmp(line, "reset\n")) {
        // Bemenu returns the assigned index as a bool, including zero.
        bm_menu_set_highlighted_index(menu, 0);
        return true;
    }
    if (!strcmp(line, "next\n"))
        return bm_sophia_menu_input(menu, 9, NULL, 0) == BM_SOPHIA_INPUT_APPLIED;
    unsigned x, y;
    if (sscanf(line, "%u %u", &x, &y) != 2 || x >= 640 || y >= 360)
        return false;
    // Use only the last painted row interiors for tablet hit testing.
    for (unsigned i = 0; i < pixels->row_count; ++i) {
        const struct bm_sophia_painted_row *r = &pixels->rows[i];
        if (x >= r->x && x - r->x < r->width && y >= r->y && y - r->y < r->height) {
            const struct bm_item *target = r->item;
            bm_menu_set_highlighted_index(menu, i);
            return bm_menu_get_highlighted_item(menu) == target;
        }
    }
    return true;
}

// The virtual head omits alpha and doubles each logical pixel.
static unsigned long rgb_checksum(const struct bm_sophia_pixels *pixels)
{
    unsigned long crc = crc32(0, NULL, 0);
    for (unsigned y = 0; y < 360; ++y) {
        unsigned char row[640 * 3];
        const unsigned char *src = pixels->data + y * pixels->stride;
        for (unsigned x = 0; x < 640; ++x) {
            row[3*x] = src[4*x+2];
            row[3*x+1] = src[4*x+1];
            row[3*x+2] = src[4*x];
        }
        crc = crc32(crc, row, sizeof row);
    }
    return crc;
}

int main(void)
{
    const char *dirs[] = {"/System/Library/Fonts/Inter"};
    struct bm_sophia_fonts *fonts = bm_sophia_fonts_new(dirs, 1);
    if (!fonts) {
        fputs("menu: no guest Inter fonts\n", stderr);
        return 1;
    }
    struct bm_menu *menu = preview();
    struct bm_sophia_raster *raster = bm_sophia_raster_new(640, 360, 1);
    struct bm_sophia_pixels pixels = {0};
    bool ok = menu && raster;
    unsigned frame = 0;
    char line[64];
    while (ok && fgets(line, sizeof line, stdin)) {
        ok = update(menu, &pixels, line) &&
             bm_sophia_raster_paint(raster, menu, &pixels) &&
             pixels.row_count == 4 && pixels.stride == 2560 && pixels.height == 360;
        if (ok) {
            fprintf(stderr, "MENU %u %08lx %s\n", ++frame, rgb_checksum(&pixels),
                    bm_item_get_text(bm_menu_get_highlighted_item(menu)));
            ok = fwrite(pixels.data, pixels.stride, pixels.height, stdout) == pixels.height &&
                 fflush(stdout) == 0;
        }
    }
    if (!ok)
        fprintf(stderr, "menu: failed at frame %u, rows %u\n", frame + 1, pixels.row_count);
    bm_sophia_raster_free(raster);
    if (menu) bm_menu_free(menu);
    return bm_sophia_fonts_free(fonts) && ok && frame && !ferror(stdin) ? 0 : 1;
}
