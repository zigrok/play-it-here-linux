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

static void draw(uint32_t *pixels, const Prompt *p) {
    uint32_t *dst = pixels + p->y * SIDE + p->x;
    uint32_t bg = dst[0];
    int tile = p->button;
    if (deck && (tile == LB || tile == RB))
        tile = tile == LB ? 7 : 8;
    int left = (67 - p->width) / 2;
    for (int y = 0; y < HEIGHT; y++)
        for (int x = 0; x < p->width; x++)
            dst[y * SIDE + x] = blend(buttons[tile * HEIGHT + y][left + x], bg);
}

static ID3D11Device5Vtbl methods;
static ID3D11Device5Vtbl *original;
static SRWLOCK lock = SRWLOCK_INIT;

static HRESULT WINAPI create_texture(ID3D11Device5 *device, const D3D11_TEXTURE2D_DESC *desc,
                                     const D3D11_SUBRESOURCE_DATA *data, ID3D11Texture2D **out) {
    uint32_t *copy = NULL;
    D3D11_SUBRESOURCE_DATA changed;
    if (out && desc && desc->Width == SIDE && desc->Height == SIDE &&
        desc->Format == DXGI_FORMAT_B8G8R8A8_UNORM && desc->ArraySize == 1 &&
        desc->MipLevels == 1 && data && data->pSysMem && data->SysMemPitch == SIDE * 4) {
        for (size_t i = 0; i < sizeof prompts / sizeof *prompts; i++) {
            if (!matches(data->pSysMem, &prompts[i]))
                continue;
            if (!copy) {
                size_t bytes = SIDE * SIDE * sizeof *copy;
                copy = malloc(bytes);
                if (!copy)
                    break;
                memcpy(copy, data->pSysMem, bytes);
                changed = *data;
                changed.pSysMem = copy;
            }
            draw(copy, &prompts[i]);
        }
    }
    HRESULT hr = original->CreateTexture2D(device, desc, copy ? &changed : data, out);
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
