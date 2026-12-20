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
static void help_art(uint32_t *pixels, int use_deck, int stride) {
    HMODULE self = (HMODULE)&__ImageBase;
    HRSRC resource =
        FindResourceW(self, MAKEINTRESOURCEW(use_deck ? 101 : 102), MAKEINTRESOURCEW(10));
    if (!resource)
        return;
    const uint32_t *runs = LockResource(LoadResource(self, resource));
    DWORD count = SizeofResource(self, resource) / 8;
    if (!runs)
        return;
    enum { WIDTH = 1920, ROWS = 1012 };
    size_t total = 0;
    for (DWORD i = 0; i < count; i++) {
        if (runs[2 * i] > WIDTH * ROWS - total)
            return;
        total += runs[2 * i];
    }
    if (total != WIDTH * ROWS)
        return;
    size_t pos = 0;
    for (DWORD i = 0; i < count; i++)
        for (uint32_t n = 0; n < runs[2 * i]; n++, pos++)
            pixels[(pos / WIDTH) * stride + pos % WIDTH] = runs[2 * i + 1];
}

// The game keeps the Help atlas across menu visits. Keep a copy of only its
// original panel and refresh that rectangle on the immediate rendering thread.
typedef int(WINAPI *ActivePad)(void);
static ActivePad input_slot, display_row;
static ID3D11Texture2D *config_atlas;
static int last_row = -1;
static const uint32_t *footer;
enum { ROW_WIDTH = 1070, ROW_HEIGHT = 48 };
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
    if (views && now - checked >= (config_atlas ? 32 : 100) &&
        TryAcquireSRWLockExclusive(&panel_lock)) {
        for (UINT i = 0; (atlas || config_atlas) && i < count; i++) {
            if (!views[i])
                continue;
            ID3D11Resource *res = NULL;
            ID3D11ShaderResourceView_GetResource(views[i], &res);
            if (!res)
                continue;
            BOOL is_panel = res == (ID3D11Resource *)atlas;
            BOOL is_config = res == (ID3D11Resource *)config_atlas;
            ID3D11Resource_Release(res);
            if (is_config) {
                checked = now;
                int row = display_row();
                if (row >= 0 && row < 7) {
                    int variant = row + (current_style() + 1) * 7;
                    if (variant != last_row) {
                        D3D11_BOX box = {2624, 1573, 0, 2624 + ROW_WIDTH, 1573 + ROW_HEIGHT, 1};
                        ctx_original->UpdateSubresource(
                            ctx, (ID3D11Resource *)config_atlas, 0, &box,
                            footer + variant * ROW_WIDTH * ROW_HEIGHT, ROW_WIDTH * 4, 0);
                        last_row = variant;
                    }
                }
                break;
            }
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
                is_config = display_row && footer && i == 3 && matches(data->pSysMem, &prompts[8]);
                use_deck = current_style();
                if (use_deck < 0)
                    break;
                size_t bytes = SIDE * SIDE * sizeof *copy;
                copy = malloc(bytes);
                if (!copy)
                    break;
                memcpy(copy, data->pSysMem, bytes);
                changed = *data;
                changed.pSysMem = copy;
                // Only replace the English Help panel if both English
                // footer keys match and our View shortcuts are loaded.
                if (is_help)
                    help_art(copy, use_deck, SIDE);
            }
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
        last_row = -1;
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
                HMODULE self = (HMODULE)&__ImageBase;
                HRSRC res = FindResourceW(self, MAKEINTRESOURCEW(103), MAKEINTRESOURCEW(10));
                if (res && SizeofResource(self, res) == ROW_WIDTH * ROW_HEIGHT * 21 * 4) {
                    footer = LockResource(LoadResource(self, res));
                    display_row = (ActivePad)GetProcAddress(pad, "ACDisplay");
                }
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
                        ctx->lpVtbl = &ctx_methods;
                    }
                    ID3D11DeviceContext4_Release(ctx);
                }
                if (base)
                    ID3D11DeviceContext_Release(base);
            }
            original = v5->lpVtbl;
            methods = *original;
            methods.CreateTexture2D = create_texture;
            v5->lpVtbl = &methods;
        }
        ReleaseSRWLockExclusive(&lock);
        ID3D11Device5_Release(v5);
    }
    return hr;
}
