// ANONYMOUS;CODE (Steam, English, build 12151712). Proton/DXVK x86 only.
// Replace keyboard legends in the initial upload, never on the game files.
#define COBJMACROS
#include <d3d11_4.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

enum Button { A, B, Y, LB, RB, PAD, STICK };
typedef struct {
    int x, y, width;
    enum Button button;
    uint32_t fingerprint;
} Prompt;

enum { SIDE = 4096, HEIGHT = 33 };
static const Prompt prompts[] = {
    // Help and legal
    {1522, 1039, 40, Y, 0x50b4831eu},
    {1783, 1039, 33, B, 0xd087a752u},
    {1789, 2230, 33, B, 0x2b621616u},
    // Config
    {2629, 1580, 35, PAD, 0x7b3b3081u},
    {2787, 1580, 33, LB, 0x64d7225au},
    {2821, 1580, 33, RB, 0x24134031u},
    {3074, 1580, 40, Y, 0x3dbb70ddu},
    {3394, 1580, 33, A, 0x74cdb08eu},
    {3570, 1580, 33, B, 0x3f01fb3du},
    // Tips
    {2606, 1630, 35, PAD, 0xe5c6906eu},
    {2775, 1630, 33, LB, 0xba150ad9u},
    {2809, 1630, 33, RB, 0x347cf100u},
    {3071, 1631, 67, STICK, 0xd049f8dbu},
    {3345, 1630, 33, A, 0x1eace5d9u},
    {3543, 1630, 33, B, 0x09072f02u},
    // Load and Save
    {95, 3943, 35, PAD, 0x9e2cd091u},
    {258, 3943, 33, A, 0x74cdb08eu},
    {437, 3943, 40, Y, 0x3dbb70ddu},
    {675, 3943, 33, B, 0x93113a05u},
    // Auto Load
    {3559, 1100, 35, PAD, 0x4e476b21u},
    {3718, 1100, 33, A, 0x74cdb08eu},
    {3895, 1100, 33, B, 0x3f01fb3du},
};

// FNV-1a of the original keycap's (green + alpha) / 2 plane. No assets
// from the game are bundled. Unknown layouts and languages pass through.
static int matches(const uint32_t *pixels, const Prompt *p) {
    uint32_t h = 2166136261u;
    for (int y = 0; y < HEIGHT; y++)
        for (int x = 0; x < p->width; x++) {
            uint32_t c = pixels[(p->y + y) * SIDE + p->x + x];
            h = (h ^ ((((c >> 8) & 255) + (c >> 24)) / 2)) * 16777619u;
        }
    return h == p->fingerprint;
}

// Generated at build time from the SVG. Tile order follows enum Button,
// with two additional tiles for the Deck shoulder labels.
#include "ac-buttons.h"
static int deck;

static uint32_t blend(uint32_t fg, uint32_t bg) {
    unsigned a = fg >> 24;
    if (!a)
        return bg;
    if (a == 255)
        return fg;
    unsigned back = (bg >> 24) * (255 - a);
    unsigned total = a * 255 + back;
    uint32_t out = ((total + 127) / 255) << 24;
    for (int shift = 0; shift < 24; shift += 8) {
        unsigned f = (fg >> shift) & 255, b = (bg >> shift) & 255;
        out |= ((f * a * 255 + b * back + total / 2) / total) << shift;
    }
    return out;
}

static void draw(uint32_t *pixels, const Prompt *p, int use_deck, int stride) {
    uint32_t *dst = pixels + p->y * stride + p->x;
    uint32_t bg = dst[0];
    int tile = p->button;
    if (use_deck && (tile == LB || tile == RB))
        tile = tile == LB ? 7 : 8;
    int left = (67 - p->width) / 2;
    for (int y = 0; y < HEIGHT; y++)
        for (int x = 0; x < p->width; x++)
            dst[y * stride + x] = blend(buttons[tile * HEIGHT + y][left + x], bg);
}

// Match the active emulated XInput slot through the game's existing Steam API.
// Steam Input v006 reports 2/3 for Xbox 360/One and 14 for Steam Deck.
static int hardware_style(int slot) {
    HMODULE api = GetModuleHandleW(L"steam_api.dll");
    if (!api || slot < 0)
        return deck;
    void *(__cdecl * get_input)(void) = (void *)GetProcAddress(api, "SteamAPI_SteamInput_v006");
    int(__cdecl * init)(void *, unsigned char) =
        (void *)GetProcAddress(api, "SteamAPI_ISteamInput_Init");
    uint64_t(__cdecl * handle)(void *, int) =
        (void *)GetProcAddress(api, "SteamAPI_ISteamInput_GetControllerForGamepadIndex");
    int(__cdecl * type)(void *, uint64_t) =
        (void *)GetProcAddress(api, "SteamAPI_ISteamInput_GetInputTypeForHandle");
    if (!get_input || !init || !handle || !type)
        return deck;
    void *input = get_input();
    if (!input)
        return deck;
    static LONG started;
    if (!InterlockedExchange(&started, 1))
        init(input, 0);
    void(__cdecl * run)(void *, unsigned char) =
        (void *)GetProcAddress(api, "SteamAPI_ISteamInput_RunFrame");
    if (run)
        run(input, 0);
    uint64_t id = handle(input, slot);
    if (!id)
        return 0; // Direct Xbox controller outside Steam Input.
    switch (type(input, id)) {
    case 2:
    case 3:
        return 0;
    case 14:
        return 1;
    default:
        return deck;
    }
}

extern IMAGE_DOS_HEADER __ImageBase;
static BOOL unpack(uint32_t *pixels, int id, int width, int rows, int stride) {
    HMODULE self = (HMODULE)&__ImageBase;
    HRSRC resource = FindResourceW(self, MAKEINTRESOURCEW(id), MAKEINTRESOURCEW(10));
    if (!resource)
        return FALSE;
    const uint32_t *runs = LockResource(LoadResource(self, resource));
    DWORD count = SizeofResource(self, resource) / 8;
    if (!runs)
        return FALSE;

    size_t total = 0;
    for (DWORD i = 0; i < count; i++) {
        if (runs[2 * i] > (size_t)width * rows - total)
            return FALSE;
        total += runs[2 * i];
    }
    if (total != (size_t)width * rows)
        return FALSE;
    size_t pos = 0;
    for (DWORD i = 0; i < count; i++)
        for (uint32_t n = 0; n < runs[2 * i]; n++, pos++)
            pixels[(pos / width) * stride + pos % width] = runs[2 * i + 1];
    return TRUE;
}
static void help_art(uint32_t *pixels, int use_deck, int stride) {
    unpack(pixels, use_deck ? 101 : 102, 1920, 1012, stride);
}

// The game keeps the Help atlas across menu visits. Keep a copy of only its
// original panel and refresh that rectangle on the immediate rendering thread.
typedef int(WINAPI *ActivePad)(void);
static ActivePad input_slot;
static int(WINAPI *config_input)(int);
static ID3D11Texture2D *config_atlas;
static ID3D11DeviceContext4Vtbl ctx_methods, *ctx_original;
static ID3D11Texture2D *atlas;
static uint32_t *keyboard;
static int last_style = -1;
static DWORD checked;
enum { PANEL_BYTES = 1920 * 1080 * 4 };
static SRWLOCK panel_lock = SRWLOCK_INIT;

static int current_style(void) {
    const char *style = getenv("AC_PROMPTS");
    if (!input_slot || (style && strcmp(style, "auto")))
        return deck;
    int index = input_slot();
    if (index == -2)
        return -1;
    return hardware_style(index);
}

static void remember_panel(ID3D11Texture2D *texture, const uint32_t *pixels, int style) {
    AcquireSRWLockExclusive(&panel_lock);
    if (!keyboard)
        keyboard = malloc(PANEL_BYTES);
    if (keyboard) {
        for (int y = 0; y < 1080; y++)
            memcpy(keyboard + y * 1920, pixels + y * SIDE, 1920 * 4);
        ID3D11Texture2D_AddRef(texture);
        if (atlas)
            ID3D11Texture2D_Release(atlas);
        atlas = texture;
        last_style = style;
    }
    ReleaseSRWLockExclusive(&panel_lock);
}

static void WINAPI bind_views(ID3D11DeviceContext4 *ctx, UINT start, UINT count,
                              ID3D11ShaderResourceView *const *views) {
    DWORD now = GetTickCount();
    if (views && now - checked >= 100 && TryAcquireSRWLockExclusive(&panel_lock)) {
        for (UINT i = 0; atlas && i < count; i++) {
            if (!views[i])
                continue;
            ID3D11Resource *res = NULL;
            ID3D11ShaderResourceView_GetResource(views[i], &res);
            if (!res)
                continue;
            BOOL is_panel = res == (ID3D11Resource *)atlas;
            ID3D11Resource_Release(res);
            if (!is_panel)
                continue;
            checked = now;
            int style = current_style();
            if (style != last_style) {
                uint32_t *panel = malloc(PANEL_BYTES);
                if (panel) {
                    memcpy(panel, keyboard, PANEL_BYTES);
                    if (style >= 0) {
                        help_art(panel, style, 1920);
                        draw(panel, &prompts[0], style, 1920);
                        draw(panel, &prompts[1], style, 1920);
                    }
                    D3D11_BOX region = {0, 0, 0, 1920, 1080, 1};
                    ctx_original->UpdateSubresource(ctx, (ID3D11Resource *)atlas, 0, &region, panel,
                                                    1920 * 4, 0);
                    free(panel);
                    last_style = style;
                }
            }
            break;
        }
        ReleaseSRWLockExclusive(&panel_lock);
    }
    ctx_original->PSSetShaderResources(ctx, start, count, views);
}
static ID3D11Device5Vtbl methods;
static ID3D11Device5Vtbl *original;
static SRWLOCK lock = SRWLOCK_INIT;

// This build draws Config as four-vertex triangle strips in 1920x1080
// coordinates. Track only the most recent quad and validate its binding.
typedef struct {
    float x, y;
    uint32_t tint;
    float u, v;
} Vertex;
static Vertex quad[4];
static ID3D11Buffer *source, *extra;
static int state;
static BOOL in_config;
enum { SHEET_Y = 2600 };
static HRESULT WINAPI create_buffer(ID3D11Device5 *dev, const D3D11_BUFFER_DESC *d,
                                    const D3D11_SUBRESOURCE_DATA *data, ID3D11Buffer **out) {
    HRESULT hr = original->CreateBuffer(dev, d, data, out);
    if (config_atlas && SUCCEEDED(hr) && out && data && d->ByteWidth == sizeof quad &&
        (d->BindFlags & D3D11_BIND_VERTEX_BUFFER)) {
        source = *out;
        memcpy(quad, data->pSysMem, sizeof quad);
    }
    return hr;
}
static void WINAPI update(ID3D11DeviceContext4 *ctx, ID3D11Resource *r, UINT sub,
                          const D3D11_BOX *box, const void *data, UINT pitch, UINT slice) {
    if (config_atlas && data && r && !sub) {
        D3D11_RESOURCE_DIMENSION dim;
        ID3D11Resource_GetType(r, &dim);
        if (dim == D3D11_RESOURCE_DIMENSION_BUFFER) {
            D3D11_BUFFER_DESC b;
            ID3D11Buffer_GetDesc((ID3D11Buffer *)r, &b);
            if ((b.BindFlags & D3D11_BIND_VERTEX_BUFFER) &&
                (box ? box->right - box->left : b.ByteWidth) == sizeof quad) {
                source = (ID3D11Buffer *)r;
                memcpy(quad, data, sizeof quad);
            }
        }
    }
    ctx_original->UpdateSubresource(ctx, r, sub, box, data, pitch, slice);
}

static void submit(ID3D11DeviceContext4 *ctx, Vertex *vertices) {
    UINT stride = sizeof(Vertex), offset = 0;
    // Holding the binding alone is insufficient when switching buffers.
    ID3D11Buffer_AddRef(source);
    ctx_original->UpdateSubresource(ctx, (ID3D11Resource *)extra, 0, NULL, vertices, 0, 0);
    ctx_original->IASetVertexBuffers(ctx, 0, 1, &extra, &stride, &offset);
    ctx_original->Draw(ctx, 4, 0);
    ctx_original->IASetVertexBuffers(ctx, 0, 1, &source, &stride, &offset);
    ID3D11Buffer_Release(source);
}
static void sprite(ID3D11DeviceContext4 *ctx, int x, int y, int u, int v, int w, int h,
                   uint32_t tint) {
    Vertex a[4];
    for (int i = 0; i < 4; i++) {
        int dx = i >= 2 ? w : 0, dy = i % 2 ? h : 0;
        a[i] = (Vertex){x - 960 + dx, y - 540 + dy, tint, (u + dx) / (float)SIDE,
                        (v + dy) / (float)SIDE};
    }
    submit(ctx, a);
}

// The footer shader reads source colors directly. Tint the game's own
// monochrome masks in unused atlas space, leaving the originals untouched.
enum { MASK_Y = SHEET_Y + 1060 };
static void tint_mask(uint32_t *pixels, int dest, int u, int v, int w, int h, uint32_t color) {
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++) {
            uint32_t a = pixels[(v + y) * SIDE + u + x] & 0xff000000;
            pixels[(MASK_Y + y) * SIDE + dest + x] = a | color;
        }
}

// The menu's footer shader ignores vertex tint. Keep an unmodified copy of
// the Display sprites, and fade their alpha in a spare part of the atlas.
// Only update during a transition. Other Config pages never sample this area.
enum { FADE_X = 1600, FADE_W = 1080, FADE_H = 784, BAR_Y = SHEET_Y + 800, FADE_MS = 150 };
static uint32_t *fade_pixels, *fade_buffer;
static int display_row, last_alpha = -1;
static DWORD fade_start, last_draw;
static BOOL showing;
static float start_opacity, opacity;

static void fade_init(const uint32_t *pixels) {
    const size_t bytes = (FADE_W * FADE_H + 1600 * 68) * sizeof(uint32_t);
    if (!fade_pixels)
        fade_pixels = malloc(bytes);
    if (!fade_buffer)
        fade_buffer = malloc(bytes);
    if (!fade_pixels || !fade_buffer)
        return;
    for (int y = 0; y < FADE_H; y++)
        memcpy(fade_pixels + y * FADE_W, pixels + (SHEET_Y + y) * SIDE, FADE_W * 4);
    for (int y = 0; y < 68; y++)
        memcpy(fade_pixels + FADE_W * FADE_H + y * 1600, pixels + (1754 + y) * SIDE + 1, 1600 * 4);
    last_alpha = -1;
    last_draw = 0;
}
static void fade_upload(ID3D11DeviceContext4 *ctx, int alpha) {
    if (last_alpha == alpha)
        return;
    last_alpha = alpha;
    for (int i = 0; i < FADE_W * FADE_H + 1600 * 68; i++) {
        uint32_t c = fade_pixels[i];
        fade_buffer[i] = (c & 0xffffff) | ((((c >> 24) * alpha + 127) / 255) << 24);
    }
    D3D11_BOX sheet = {FADE_X, SHEET_Y, 0, FADE_X + FADE_W, SHEET_Y + FADE_H, 1};
    D3D11_BOX bar = {FADE_X, BAR_Y, 0, FADE_X + 1600, BAR_Y + 68, 1};
    ctx_original->UpdateSubresource(ctx, (ID3D11Resource *)config_atlas, 0, &sheet, fade_buffer,
                                    FADE_W * 4, 0);
    ctx_original->UpdateSubresource(ctx, (ID3D11Resource *)config_atlas, 0, &bar,
                                    fade_buffer + FADE_W * FADE_H, 1600 * 4, 0);
}

// Keep Display visible over the outgoing Sound animation, including when
// the user reverses direction before a transition has finished.
static int fade_state(int row) {
    if (row < 0 || !fade_pixels || !fade_buffer)
        return row;
    DWORD now = GetTickCount();
    if (!last_draw || now - last_draw > 350) {
        opacity = start_opacity = 0;
        showing = FALSE;
        display_row = 0;
    }
    last_draw = now;
    if (showing != !!row) {
        fade_start = now;
        showing = !!row;
        start_opacity = opacity;
    }
    float t = min(now - fade_start, FADE_MS) / (float)FADE_MS;
    t = t * t * (3 - 2 * t);
    opacity = start_opacity + ((showing ? 1.f : 0.f) - start_opacity) * t;
    if (row || !opacity)
        display_row = row;
    return display_row;
}

static void display_page(ID3D11DeviceContext4 *ctx) {
    const int x = 150, y = 722;
    const uint32_t white = 0xffffffff;
    int style = current_style() + 1;
    if (state) {
        // Inactive tabs retain the native spacing and icons.
        static const int centers[3][2] = {{409, 281}, {299, 413}, {213, 562}};
        for (int i = 0; i < 3; i++) {
            int cx = centers[i][0], cy = centers[i][1];
            sprite(ctx, cx - 67, cy - 67, 3949, 445, 134, 134, white);
            sprite(ctx, cx - 65, cy - 65, 0, MASK_Y, 130, 130, white);
        }
        sprite(ctx, 367, 234, 270, MASK_Y, 90, 90, white);
        sprite(ctx, 261, 369, 370, MASK_Y, 82, 84, white);
        sprite(ctx, 167, 523, 460, MASK_Y, 92, 73, white);
    }
    sprite(ctx, x - 67, y - 67, 3949, 445, 134, 134, white);
    sprite(ctx, x - 65, y - 65, state ? 135 : 0, MASK_Y, 130, 130, white);
    sprite(ctx, x - 50, y - 50, state ? 100 : 0, SHEET_Y, 100, 100, white);
    if (state) {
        int index = state - 1, size = index % 4, row = (index >> 2) & 1;
        BOOL pending = index & 8;
        int message = index / 16;
        int hint = message ? message + 1 : !!size;
        int xoff = 0, bar_x = 1, bar_y = 1754;
        if (fade_pixels && fade_buffer && opacity < 1.f) {
            fade_upload(ctx, (int)(opacity * 255 + .5f));
            xoff = bar_x = FADE_X;
            bar_y = BAR_Y;
        }
        sprite(ctx, 803, 163, xoff + 244, SHEET_Y, 480, 92, white);
        sprite(ctx, 588 - 77 * row, 303 + 105 * row, bar_x, bar_y, 1600, 68, white);
        // Labels and the two groups of segmented options follow the native arc.
        sprite(ctx, 702, 303, xoff, SHEET_Y + 100, 430, 68, white);
        sprite(ctx, 625, 408, xoff, SHEET_Y + (size ? 168 : 236), 430, 68, white);
        sprite(ctx, 1132, 303, xoff + 440, SHEET_Y + 100 + 68 * !!size, 604, 68, white);
        sprite(ctx, 1055, 408, xoff, SHEET_Y + 304 + 68 * size, 780, 68, white);
        sprite(ctx, 620, 518, xoff, SHEET_Y + 582 + 48 * hint, 800, 48, white);
        sprite(ctx, 1580, 505, xoff + (pending ? 615 : 452), SHEET_Y + 236, 156, 68, white);
    }
    sprite(ctx, 822, 1030, 0, SHEET_Y + 792 + (style * 2 + !!state) * 44, 1070, 44, white);
}

static void WINAPI config_draw(ID3D11DeviceContext4 *ctx, UINT count, UINT start) {
    if (!config_atlas || !source || count != 4 || start)
        goto normal;
    int u = (int)(quad[0].u * SIDE), v = (int)(quad[0].v * SIDE);
    if (!in_config && u != 3321)
        goto normal;
    ID3D11ShaderResourceView *view = NULL;
    ctx_original->PSGetShaderResources(ctx, 0, 1, &view);
    if (!view)
        goto normal;
    ID3D11Resource *r = NULL;
    ID3D11ShaderResourceView_GetResource(view, &r);
    ID3D11ShaderResourceView_Release(view);
    if (!r)
        goto normal;
    ID3D11Resource_Release(r);
    if (r != (ID3D11Resource *)config_atlas)
        goto normal;
    UINT stride = 0, off = 0;
    ID3D11Buffer *b = NULL;
    ctx_original->IAGetVertexBuffers(ctx, 0, 1, &b, &stride, &off);
    if (b)
        ID3D11Buffer_Release(b);
    if (b != source || stride != sizeof(Vertex) || off)
        goto normal;
    // The rotating text, sound and voice captions uniquely identify each page.
    if (u == 3321 && (v == 445 || v == 1 || v == 230)) {
        int page = v == 445 ? 1 : v == 1 ? 2 : 3;
        state = fade_state(config_input(page));
        in_config = state >= 0;
        if (state > 0)
            return;
        goto normal;
    }
    if (!in_config)
        goto normal;
    if (u == 2554 && v == 1555) {
        in_config = FALSE;
        ctx_original->Draw(ctx, count, start);
        display_page(ctx);
        return;
    }
    if (state > 0) {
        // Keep all three original icons. Move the rotating selection to Display.
        if (u == 3789 && v == 445) {
            Vertex ring[4];
            float x = (quad[0].x + quad[3].x) / 2, y = (quad[0].y + quad[3].y) / 2;
            for (int i = 0; i < 4; i++) {
                ring[i] = quad[i];
                ring[i].x += 150 - 960 - x;
                ring[i].y += 722 - 540 - y;
            }
            submit(ctx, ring);
            return;
        }
        return;
    }
normal:
    ctx_original->Draw(ctx, count, start);
}

static HRESULT WINAPI create_texture(ID3D11Device5 *device, const D3D11_TEXTURE2D_DESC *desc,
                                     const D3D11_SUBRESOURCE_DATA *data, ID3D11Texture2D **out) {
    uint32_t *copy = NULL;
    D3D11_SUBRESOURCE_DATA changed;
    int use_deck = deck;
    BOOL is_help = FALSE, is_config = FALSE;
    if (out && desc && desc->Width == SIDE && desc->Height == SIDE &&
        desc->Format == DXGI_FORMAT_B8G8R8A8_UNORM && desc->ArraySize == 1 &&
        desc->MipLevels == 1 && data && data->pSysMem && data->SysMemPitch == SIDE * 4) {
        for (size_t i = 0; i < sizeof prompts / sizeof *prompts; i++) {
            if (!matches(data->pSysMem, &prompts[i]))
                continue;
            if (!copy) {
                is_help = input_slot && i == 0 && matches(data->pSysMem, &prompts[1]);
                is_config = config_input && extra && i == 3 && matches(data->pSysMem, &prompts[8]);
                use_deck = current_style();
                if (use_deck < 0 && !is_config)
                    break;
                size_t bytes = SIDE * SIDE * sizeof *copy;
                copy = malloc(bytes);
                if (!copy) {
                    is_config = FALSE;
                    break;
                }
                memcpy(copy, data->pSysMem, bytes);
                if (is_config) {
                    is_config = unpack(copy + SHEET_Y * SIDE, 103, 1536, 1056, SIDE);
                    if (is_config) {
                        tint_mask(copy, 0, 3964, 230, 130, 130, 0x0084ff);
                        tint_mask(copy, 135, 3964, 230, 130, 130, 0xff0000);
                        tint_mask(copy, 270, 3967, 581, 90, 90, 0x0084ff);
                        tint_mask(copy, 370, 3967, 673, 82, 84, 0x0084ff);
                        tint_mask(copy, 460, 3964, 362, 92, 73, 0x0084ff);
                    }
                    if (is_config)
                        for (int y = 1573; y < 1621; y++)
                            memset(copy + y * SIDE + 2624, 0, 1070 * 4);
                }
                changed = *data;
                changed.pSysMem = copy;
                // Only replace the English Help panel if both English
                // footer keys match and our View shortcuts are loaded.
                if (is_help)
                    help_art(copy, use_deck, SIDE);
            }
            if (!is_config && use_deck >= 0)
                draw(copy, &prompts[i], use_deck, SIDE);
        }
    }
    HRESULT hr = original->CreateTexture2D(device, desc, copy ? &changed : data, out);
    if (is_help && SUCCEEDED(hr) && *out && desc->Usage == D3D11_USAGE_DEFAULT && ctx_original)
        remember_panel(*out, data->pSysMem, use_deck);
    if (is_config && SUCCEEDED(hr) && *out && desc->Usage == D3D11_USAGE_DEFAULT && ctx_original) {
        AcquireSRWLockExclusive(&panel_lock);
        ID3D11Texture2D_AddRef(*out);
        if (config_atlas)
            ID3D11Texture2D_Release(config_atlas);
        config_atlas = *out;
        fade_init(copy);
        in_config = FALSE;
        ReleaseSRWLockExclusive(&panel_lock);
    }
    free(copy);
    return hr;
}

HRESULT WINAPI D3D11CreateDevice(IDXGIAdapter *adapter, D3D_DRIVER_TYPE type, HMODULE module,
                                 UINT flags, const D3D_FEATURE_LEVEL *levels, UINT count, UINT sdk,
                                 ID3D11Device **device, D3D_FEATURE_LEVEL *level,
                                 ID3D11DeviceContext **context) {
    // Load Proton's own DXVK by absolute path to avoid resolving this proxy.
    WCHAR path[MAX_PATH];
    UINT len = GetSystemDirectoryW(path, MAX_PATH);
    if (!len || len >= MAX_PATH - 12)
        return E_FAIL;
    lstrcatW(path, L"\\d3d11.dll");
    HMODULE dx = LoadLibraryW(path);
    if (!dx)
        return E_FAIL;
    PFN_D3D11_CREATE_DEVICE create = (void *)GetProcAddress(dx, "D3D11CreateDevice");
    if (!create || create == D3D11CreateDevice)
        return E_FAIL;
    HRESULT hr = create(adapter, type, module, flags, levels, count, sdk, device, level, context);
    if (FAILED(hr) || !device || !*device)
        return hr;

    const char *style = getenv("AC_PROMPTS");
    if (style && !strcmp(style, "off"))
        return hr;
    // Only use DXVK's unified device interface. Leave other implementations alone.
    ID3D11Device5 *v5 = NULL;
    if (SUCCEEDED(ID3D11Device_QueryInterface(*device, &IID_ID3D11Device5, (void **)&v5))) {
        AcquireSRWLockExclusive(&lock);
        if (!original && (void *)v5 == (void *)*device) {
            const char *flag = getenv("SteamDeck");
            deck = flag && !strcmp(flag, "1");
            if (style && !strcmp(style, "xbox"))
                deck = 0;
            if (style && !strcmp(style, "deck"))
                deck = 1;
            HMODULE pad = GetModuleHandleW(L"xinput1_4.dll");
            if (pad)
                input_slot = (ActivePad)GetProcAddress(pad, "ACActivePad");
            if (input_slot && getenv("AC_DIRECT")) {
                config_input = (void *)GetProcAddress(pad, "ACConfig");
            }
            if (input_slot) {
                ID3D11DeviceContext *base = NULL;
                ID3D11Device5_GetImmediateContext(v5, &base);
                ID3D11DeviceContext4 *ctx = NULL;
                if (base && SUCCEEDED(ID3D11DeviceContext_QueryInterface(
                                base, &IID_ID3D11DeviceContext4, (void **)&ctx))) {
                    if ((void *)base == (void *)ctx) {
                        ctx_original = ctx->lpVtbl;
                        ctx_methods = *ctx_original;
                        ctx_methods.PSSetShaderResources = bind_views;
                        if (config_input) {
                            D3D11_BUFFER_DESC d = {.ByteWidth = sizeof quad,
                                                   .Usage = D3D11_USAGE_DEFAULT,
                                                   .BindFlags = D3D11_BIND_VERTEX_BUFFER};
                            if (SUCCEEDED(ID3D11Device_CreateBuffer(*device, &d, NULL, &extra))) {
                                ctx_methods.Draw = config_draw;
                                ctx_methods.UpdateSubresource = update;
                            }
                        }
                        ctx->lpVtbl = &ctx_methods;
                    }
                    ID3D11DeviceContext4_Release(ctx);
                }
                if (base)
                    ID3D11DeviceContext_Release(base);
            }
            original = v5->lpVtbl;
            methods = *original;
            if (extra)
                methods.CreateBuffer = create_buffer;
            methods.CreateTexture2D = create_texture;
            v5->lpVtbl = &methods;
        }
        ReleaseSRWLockExclusive(&lock);
        ID3D11Device5_Release(v5);
    }
    return hr;
}
