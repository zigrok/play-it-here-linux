// ANONYMOUS;CODE imports only XInput ordinals 2 and 3. Forward to Proton's
// equivalent XInput 1.3 implementation, reserving View chords in this game.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>
#include <xinput.h>

typedef DWORD(WINAPI *GetState)(DWORD, XINPUT_STATE *);
typedef DWORD(WINAPI *SetState)(DWORD, XINPUT_VIBRATION *);
static GetState read_pad;
static SetState vibrate;
static INIT_ONCE once = INIT_ONCE_STATIC_INIT;
static SRWLOCK lock = SRWLOCK_INIT;
static int disabled;
static BOOL CALLBACK setup(INIT_ONCE *o, void *arg, void **ctx) {
    (void)o;
    (void)arg;
    (void)ctx;
    const char *style = getenv("AC_PROMPTS");
    disabled = style && !strcmp(style, "off");
    HMODULE m = LoadLibraryExW(L"xinput1_3.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!m)
        return FALSE;
    read_pad = (GetState)GetProcAddress(m, "XInputGetState");
    vibrate = (SetState)GetProcAddress(m, "XInputSetState");
    return read_pad && vibrate;
}

typedef struct {
    WORD previous, swallowed, key;
    DWORD packet, exit_start, tap_until;
    BOOL chord;
    XINPUT_GAMEPAD output;
} Pad;
static Pad pads[4];
static int active = -1;
static DWORD last_pad;

static BOOL focused(void) {
    DWORD pid = 0;
    GetWindowThreadProcessId(GetForegroundWindow(), &pid);
    return pid == GetCurrentProcessId();
}

// The graphics proxy signals a visible Config footer. Never take controller
// navigation outside that menu. Changes are consumed by ac-launch.py on boot.
static DWORD config_tick, notice_until;
static int selection = -1, saved = -1, notice;
static WORD old_keys;
static int native_page;

static void save_display(void) {
    notice = 6;
    notice_until = GetTickCount() + 2300;
    WCHAR file[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, file, MAX_PATH);
    if (!n || n >= MAX_PATH - 24)
        return;
    WCHAR *name = wcsrchr(file, L'\\');
    if (!name)
        return;
    *++name = 0;
    WCHAR temp[MAX_PATH];
    if (!GetTempFileNameW(file, L"acd", 0, temp))
        return;
    wcscpy(name, L"ac-display.txt");
    HANDLE h =
        CreateFileW(temp, GENERIC_WRITE, 0, NULL, TRUNCATE_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    DWORD written = 0;
    char value = '0' + selection;
    BOOL ok = FALSE;
    if (h != INVALID_HANDLE_VALUE) {
        ok = WriteFile(h, &value, 1, &written, NULL) && written == 1 && FlushFileBuffers(h);
        CloseHandle(h);
    }
    if (ok && MoveFileExW(temp, file, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        saved = selection;
        notice = 5;
    } else {
        DeleteFileW(temp);
        notice = 6;
    }
}

static void display_action(WORD pressed) {
    if (selection < 0) {
        if (pressed & XINPUT_GAMEPAD_BACK) {
            selection = saved;
            notice = 0;
        }
    } else if (pressed & XINPUT_GAMEPAD_B)
        selection = -1;
    else if (pressed & XINPUT_GAMEPAD_A)
        save_display();
    else if (pressed & (XINPUT_GAMEPAD_DPAD_RIGHT | XINPUT_GAMEPAD_DPAD_DOWN))
        selection = (selection + 1) % 4;
    else if (pressed & (XINPUT_GAMEPAD_DPAD_LEFT | XINPUT_GAMEPAD_DPAD_UP))
        selection = (selection + 3) % 4;
}

int WINAPI ACConfig(int page) {
    DWORD now = GetTickCount();
    AcquireSRWLockExclusive(&lock);
    if (saved < 0) {
        const char *v = getenv("AC_DIRECT");
        if (!v || strlen(v) != 1 || *v < '0' || *v > '3') {
            ReleaseSRWLockExclusive(&lock);
            return -1;
        }
        saved = *v - '0';
    }
    if (now - config_tick > 350 || page != native_page) {
        selection = -1;
        notice = 0;
    }
    config_tick = now;
    native_page = page;
    WORD keys = 0;
    if (focused()) {
        if (GetAsyncKeyState(VK_F5) & 0x8000)
            keys |= XINPUT_GAMEPAD_BACK;
        if (GetAsyncKeyState(VK_F6) & 0x8000)
            keys |= XINPUT_GAMEPAD_DPAD_RIGHT;
        if (GetAsyncKeyState(VK_F7) & 0x8000)
            keys |= XINPUT_GAMEPAD_A;
        if (GetAsyncKeyState(VK_F8) & 0x8000)
            keys |= XINPUT_GAMEPAD_B;
    }
    display_action(keys & ~old_keys);
    old_keys = keys;
    int message = (notice && (LONG)(notice_until - now) > 0) ? notice - 4 : 0;
    int row = selection < 0 ? 0 : 1 + selection + 4 * saved + 16 * message;
    ReleaseSRWLockExclusive(&lock);
    return row;
}

// Steam's overlay receives hardware F12 before Wine. Use the game's
// Steamworks screenshot interface when available.
static BOOL screenshot(void) {
    HMODULE api = GetModuleHandleW(L"steam_api.dll");
    if (!api)
        return FALSE;
    void *(__cdecl * get)(void) = (void *)GetProcAddress(api, "SteamAPI_SteamScreenshots_v003");
    void(__cdecl * trigger)(void *) =
        (void *)GetProcAddress(api, "SteamAPI_ISteamScreenshots_TriggerScreenshot");
    if (!get || !trigger)
        return FALSE;
    void *screens = get();
    if (!screens)
        return FALSE;
    trigger(screens);
    return TRUE;
}

static void send_key(WORD code, BOOL release) {
    INPUT event = {0};
    event.type = INPUT_KEYBOARD;
    event.ki.wVk = code;
    event.ki.wScan = MapVirtualKeyW(code, MAPVK_VK_TO_VSC);
    event.ki.dwFlags = release ? KEYEVENTF_KEYUP : 0;
    SendInput(1, &event, sizeof event);
}

// Only inject the extra shortcuts while our own game is in the foreground.
// Do not turn the second button into an ordinary game action on View release.
static void translate(Pad *p, XINPUT_STATE *state, DWORD now) {
    WORD raw = state->Gamepad.wButtons;
    WORD view = XINPUT_GAMEPAD_BACK;
    WORD pressed = raw & ~p->previous;
    WORD other = raw & ~view;
    // The native tabs wrap 1 -> 2 -> 3 -> 1. Pause at either end
    // for Display. Forward a shoulder only when the game must also turn.
    if (saved >= 0 && now - config_tick < 200) {
        WORD left = XINPUT_GAMEPAD_LEFT_SHOULDER;
        WORD right = XINPUT_GAMEPAD_RIGHT_SHOULDER;
        WORD step = pressed & (left | right);
        BOOL open = selection >= 0;
        BOOL edge = (native_page == 1 && step == left) || (native_page == 3 && step == right);
        if (open || edge || (pressed & view)) {
            WORD forward = 0;
            if (open && step) {
                selection = -1;
                if (edge || native_page == 2)
                    forward = step;
            } else {
                display_action(open ? pressed : view);
            }
            p->chord = TRUE;
            p->tap_until = p->exit_start = 0;
            p->swallowed = raw & ~forward;
            memset(&state->Gamepad, 0, sizeof state->Gamepad);
            state->Gamepad.wButtons = forward;
            p->previous = raw;
            p->key = 0;
            goto output;
        }
    }
    if (pressed & view) {
        p->chord = FALSE;
        p->tap_until = 0;
    }
    p->swallowed &= raw;
    WORD key = 0;
    if (raw & view) {
        p->swallowed |= other;
        if (other)
            p->chord = TRUE;
        switch (other) {
        case XINPUT_GAMEPAD_LEFT_SHOULDER:
            key = VK_F11;
            break;
        case XINPUT_GAMEPAD_RIGHT_SHOULDER:
            key = VK_F12;
            break;
        case XINPUT_GAMEPAD_A:
            key = 'Q';
            break;
        case XINPUT_GAMEPAD_B:
            key = 'Z';
            break;
        case XINPUT_GAMEPAD_Y:
            key = 'C';
            break;
        case XINPUT_GAMEPAD_X:
            key = 'E';
            break;
        case XINPUT_GAMEPAD_DPAD_UP:
            key = VK_OEM_4;
            break;
        case XINPUT_GAMEPAD_DPAD_DOWN:
            key = VK_OEM_6;
            break;
        case XINPUT_GAMEPAD_START:
            if (!p->exit_start)
                p->exit_start = now;
            if (now - p->exit_start >= 1500)
                key = VK_ESCAPE;
            break;
        }
    } else if ((p->previous & view) && !p->chord)
        p->tap_until = now + 65;
    if (raw != (view | XINPUT_GAMEPAD_START))
        p->exit_start = 0;
    p->key = key;
    p->previous = raw;
    state->Gamepad.wButtons = raw & ~(view | p->swallowed);
    if (p->tap_until && (LONG)(p->tap_until - now) > 0)
        state->Gamepad.wButtons |= view;
    else
        p->tap_until = 0;
output:
    // View taps are generated after release, so report changes to the
    // translated output even if the physical packet counter did not change.
    if (memcmp(&state->Gamepad, &p->output, sizeof p->output)) {
        p->output = state->Gamepad;
        p->packet++;
    }
    state->dwPacketNumber = p->packet;
}

DWORD WINAPI XInputGetState(DWORD index, XINPUT_STATE *state) {
    if (!InitOnceExecuteOnce(&once, setup, NULL, NULL))
        return ERROR_DEVICE_NOT_CONNECTED;
    DWORD result = read_pad(index, state);
    if (disabled || index >= 4 || !state)
        return result;
    AcquireSRWLockExclusive(&lock);
    Pad *pad = &pads[index];
    WORD previous_key = pad->key;
    if (result != ERROR_SUCCESS || !focused()) {
        *pad = (Pad){0};
        if (result != ERROR_SUCCESS && active == (int)index)
            active = -1;
    } else {
        DWORD now = GetTickCount();
        XINPUT_GAMEPAD g = state->Gamepad;
        if (g.wButtons || g.bLeftTrigger > 50 || g.bRightTrigger > 50 || abs(g.sThumbLX) > 14000 ||
            abs(g.sThumbLY) > 14000 || abs(g.sThumbRX) > 14000 || abs(g.sThumbRY) > 14000) {
            active = (int)index;
            last_pad = now;
        }
        translate(pad, state, now);
    }
    WORD next_key = pad->key;
    if (previous_key != next_key)
        last_pad = GetTickCount();
    ReleaseSRWLockExclusive(&lock);
    // Never call Steam or send keys with the controller state lock held.
    if (previous_key != next_key) {
        if (previous_key)
            send_key(previous_key, TRUE);
        if (next_key && focused()) {
            if (next_key != VK_F12 || !screenshot())
                send_key(next_key, FALSE);
        }
    }
    return result;
}

DWORD WINAPI XInputSetState(DWORD index, XINPUT_VIBRATION *v) {
    if (!InitOnceExecuteOnce(&once, setup, NULL, NULL))
        return ERROR_DEVICE_NOT_CONNECTED;
    return vibrate(index, v);
}

// -2 keyboard/mouse, -1 no evidence, otherwise the last active XInput slot.
int WINAPI ACActivePad(void) {
    LASTINPUTINFO info = {sizeof info, 0};
    AcquireSRWLockShared(&lock);
    int slot = active;
    DWORD tick = last_pad;
    ReleaseSRWLockShared(&lock);
    if (GetLastInputInfo(&info) && (LONG)(info.dwTime - tick) > 120)
        return -2;
    return slot;
}
