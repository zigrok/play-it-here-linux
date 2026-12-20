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

// Small original 5x7 letterforms, rasterized at the game's native resolution.
static int deck;
static const unsigned char letters[][7] = {
    {14, 17, 17, 31, 17, 17, 17}, // A
    {30, 17, 17, 30, 17, 17, 30}, // B
    {17, 17, 10, 4, 4, 4, 4},     // Y
    {16, 16, 16, 16, 16, 16, 31}, // L
    {30, 17, 17, 30, 20, 18, 17}, // R
    {15, 16, 16, 14, 1, 1, 30},   // S
    {4, 12, 4, 4, 4, 4, 14}       // 1
};
static void label(uint32_t *dst, int cx, int letter, int scale, uint32_t color) {
    for (int y = 0; y < 7; y++)
        for (int x = 0; x < 5; x++)
            if (letters[letter][y] & (16 >> x))
                for (int i = 0; i < scale; i++)
                    for (int j = 0; j < scale; j++)
                        dst[(16 - 7 * scale / 2 + y * scale + i) * SIDE + cx - 5 * scale / 2 +
                            x * scale + j] = color;
}

static void draw(uint32_t *pixels, const Prompt *p) {
    uint32_t *dst = pixels + p->y * SIDE + p->x;
    const uint32_t ink = 0xff0a101a, white = 0xfff5f7fa;
    const uint32_t fill[] = {0xff57ed8a, 0xffff6267, 0xffffce46};
    const int mid = p->width / 2;
    enum Button b = p->button;
    uint32_t bg = dst[0];
    for (int y = 0; y < HEIGHT; y++)
        for (int x = 0; x < p->width; x++) {
            int dx = abs(x - mid), dy = abs(y - 16), r = dx * dx + dy * dy;
            uint32_t c = bg;
            if (b <= Y) {
                if (r <= 268)
                    c = r <= 227 ? fill[b] : ink;
            } else if (b == PAD) {
                if ((dx <= 5 && dy <= 15) || (dy <= 5 && dx <= 15))
                    c = white;
                if (dx <= 2 && dy <= 2)
                    c = ink;
            } else if (b == STICK) {
                if (r <= 268)
                    c = r <= 210 ? ink : white;
                if ((abs(x - mid + 23) <= 7 && dy <= 7 && y - 9 >= 2 * abs(x - mid + 23)) ||
                    (abs(x - mid - 23) <= 7 && dy <= 7 && 23 - y >= 2 * abs(x - mid - 23)))
                    c = white;
            } else if (dx <= 15 && dy <= 11 && dx + dy <= 23)
                c = white;
            dst[y * SIDE + x] = c;
        }
    if (b <= Y)
        label(dst, mid, b, 3, ink);
    if (b == LB || b == RB) {
        label(dst, mid - 6, b == LB ? 3 : 4, 2, ink);
        label(dst, mid + 6, deck ? 6 : 1, 2, ink);
    }
    if (b == STICK) {
        label(dst, mid - 5, 4, 2, white);
        label(dst, mid + 6, 5, 2, white);
    }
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
