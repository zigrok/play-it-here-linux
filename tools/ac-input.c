// ANONYMOUS;CODE imports only XInput ordinals 2 and 3. Forward to Proton's
// equivalent XInput 1.3 implementation, reserving View chords in this game.
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>
#include <xinput.h>
#include "ac-tabs.h"
#include "ac-display.h"
#include "ac-config-timing.h"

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
    Tabs tabs;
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
// navigation outside that menu. The launcher also reads the saved mode on boot.
static DWORD config_tick, notice_until;
static int selection = -1, saved = -1, notice;
enum { CYCLE_PRESET = 1u << 16 };
static unsigned old_keys;
static int native_page, display_origin;
static DisplayFocus focus = {0, 2};

static BOOL persist_display(int choice) {
    WCHAR file[MAX_PATH];
    DWORD n = GetModuleFileNameW(NULL, file, MAX_PATH);
    if (!n || n >= MAX_PATH - 24)
        return FALSE;
    WCHAR *name = wcsrchr(file, L'\\');
    if (!name)
        return FALSE;
    *++name = 0;
    WCHAR temp[MAX_PATH];
    if (!GetTempFileNameW(file, L"acd", 0, temp))
        return FALSE;
    wcscpy(name, L"ac-display.txt");
    HANDLE h =
        CreateFileW(temp, GENERIC_WRITE, 0, NULL, TRUNCATE_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    DWORD written = 0;
    char value = '0' + choice;
    BOOL ok = FALSE;
    if (h != INVALID_HANDLE_VALUE) {
        ok = WriteFile(h, &value, 1, &written, NULL) && written == 1 && FlushFileBuffers(h);
        CloseHandle(h);
    }
    if (ok && MoveFileExW(temp, file, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) {
        return TRUE;
    }
    DeleteFileW(temp);
    return FALSE;
}

// Window messages may re-enter the game. Do not hold the input lock or
// block the render thread while Wine and the compositor negotiate geometry.
static BOOL applying;
static HWND target;
static int requested;

static BOOL position(HWND window, LONG style, RECT bounds) {
    SetLastError(0);
    if (!SetWindowLongW(window, GWL_STYLE, style) && GetLastError())
        return FALSE;
    return SetWindowPos(window, NULL, bounds.left, bounds.top, bounds.right - bounds.left,
                        bounds.bottom - bounds.top,
                        SWP_FRAMECHANGED | SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOOWNERZORDER);
}

static DWORD WINAPI apply_display(void *unused) {
    (void)unused;
    const int widths[] = {0, 1024, 1280, 1920};
    HWND w = target;
    int choice = requested;
    DWORD pid = 0;
    GetWindowThreadProcessId(w, &pid);
    LONG old = GetWindowLongW(w, GWL_STYLE);
    MONITORINFO monitor = {.cbSize = sizeof monitor};
    RECT before, client;
    BOOL ok = FALSE;
    if (pid != GetCurrentProcessId() || !IsWindowVisible(w) || IsIconic(w) ||
        !GetWindowRect(w, &before) ||
        !GetMonitorInfoW(MonitorFromWindow(w, MONITOR_DEFAULTTONEAREST), &monitor))
        goto done;
    RECT bounds = monitor.rcMonitor;
    int expectedWidth = bounds.right - bounds.left;
    int expectedHeight = bounds.bottom - bounds.top;
    LONG style = old & ~(WS_OVERLAPPEDWINDOW | WS_POPUP | WS_MAXIMIZE);
    if (choice) {
        style |= WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
        RECT area = monitor.rcWork;
        int maxW = area.right - area.left, maxH = area.bottom - area.top;
        int width = min(widths[choice], maxW);
        width = min(width, maxH * 16 / 9);
        expectedWidth = width;
        expectedHeight = width * 9 / 16;
        bounds = (RECT){0, 0, expectedWidth, expectedHeight};
        if (!AdjustWindowRectEx(&bounds, style, FALSE, GetWindowLongW(w, GWL_EXSTYLE)))
            goto done;
        int outerW = bounds.right - bounds.left, outerH = bounds.bottom - bounds.top;
        int x = area.left + max(0, (maxW - outerW) / 2), y = area.top + max(0, (maxH - outerH) / 2);
        bounds = (RECT){x, y, x + outerW, y + outerH};
    } else
        style |= WS_POPUP;
    if (position(w, style, bounds)) {
        // XWayland can round a fullscreen dimension by a pixel. Wait for
        // the new client area before committing the next launch preference.
        for (int attempt = 0; attempt < 10; attempt++) {
            Sleep(60);
            if (IsWindowVisible(w) && !IsIconic(w) && GetClientRect(w, &client) &&
                abs(client.right - expectedWidth) <= 2 &&
                abs(client.bottom - expectedHeight) <= 2 &&
                MonitorFromWindow(w, MONITOR_DEFAULTTONULL) != NULL) {
                ok = persist_display(choice);
                break;
            }
        }
    }
    if (!ok && IsWindow(w))
        position(w, old, before);
done:
    AcquireSRWLockExclusive(&lock);
    if (ok)
        saved = choice;
    notice = ok ? 5 : 6;
    notice_until = GetTickCount() + 2300;
    applying = FALSE;
    ReleaseSRWLockExclusive(&lock);
    return 0;
}

static void save_display(void) {
    if (applying || !focused())
        return;
    requested = selection;
    target = GetForegroundWindow();
    applying = TRUE;
    HANDLE worker = CreateThread(NULL, 0, apply_display, NULL, 0, NULL);
    if (worker)
        CloseHandle(worker);
    else {
        applying = FALSE;
        notice = 6;
        notice_until = GetTickCount() + 2300;
    }
}

static void display_action(unsigned pressed) {
    if (selection < 0) {
        if (pressed & XINPUT_GAMEPAD_BACK) {
            selection = saved;
            focus.size_row = 0;
            if (saved)
                focus.window_size = saved;
            notice = 0;
        }
    } else if (pressed & XINPUT_GAMEPAD_B)
        selection = -1;
    else if (pressed & XINPUT_GAMEPAD_A)
        save_display();
    else if (pressed & CYCLE_PRESET) {
        // F6 still cycles all four presets with one keyboard shortcut.
        selection = (selection + 1) % 4;
        focus.size_row = selection != 0;
        if (selection)
            focus.window_size = selection;
        notice = 0;
    } else if (pressed) {
        int vertical = pressed & (XINPUT_GAMEPAD_DPAD_UP | XINPUT_GAMEPAD_DPAD_DOWN);
        int horizontal = !!(pressed & XINPUT_GAMEPAD_DPAD_RIGHT) -
                         !!(pressed & XINPUT_GAMEPAD_DPAD_LEFT);
        selection = adjust_display(&focus, selection, vertical, horizontal);
        notice = 0;
    }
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
    if (!config_tick || now - config_tick > 350)
        quick_tabs();
    if (now - config_tick > 350 || (page != native_page && !(display_origin && page == 2))) {
        display_origin = 0;
        selection = -1;
        notice = 0;
    }
    config_tick = now;
    native_page = page;
    unsigned keys = 0;
    if (focused()) {
        if (GetAsyncKeyState(VK_F5) & 0x8000)
            keys |= XINPUT_GAMEPAD_BACK;
        if (GetAsyncKeyState(VK_F6) & 0x8000)
            keys |= CYCLE_PRESET;
        if (GetAsyncKeyState(VK_F7) & 0x8000)
            keys |= XINPUT_GAMEPAD_A;
        if (GetAsyncKeyState(VK_F8) & 0x8000)
            keys |= XINPUT_GAMEPAD_B;
    }
    display_action(keys & ~old_keys);
    if (selection < 0)
        display_origin = 0;
    old_keys = keys;
    int message = (notice && (LONG)(notice_until - now) > 0) ? notice - 4 : 0;
    int row = selection < 0 ? 0 : 1 + selection + 4 * focus.size_row +
                  8 * (selection != saved) + 16 * message;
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
    if (saved >= 0 && now - config_tick < 200) {
        WORD left = XINPUT_GAMEPAD_LEFT_SHOULDER;
        WORD right = XINPUT_GAMEPAD_RIGHT_SHOULDER;
        WORD shoulders = left | right;
        WORD step = pressed & shoulders;
        int direction = step == left ? -1 : step == right ? 1 : 0;
        if (pressed & (view | XINPUT_GAMEPAD_B))
            p->tabs = (Tabs){0};
        // Back returns to the tab that opened Display, even though Sound
        // provided the native transition behind the custom artwork.
        if (selection >= 0 && display_origin && native_page == 2 && (pressed & XINPUT_GAMEPAD_B))
            direction = display_origin == 1 ? 1 : -1;
        enum TabAction action = tab_step(&p->tabs, now, native_page, selection >= 0, direction);
        if (selection >= 0 || action != TAB_IDLE || (raw & (view | shoulders))) {
            WORD forward = 0;
            p->key = 0;
            if (action == TAB_IDLE) {
                display_action(pressed);
            } else {
                if (p->tabs.entering && p->tabs.from) {
                    if (selection < 0) {
                        display_origin = native_page;
                        display_action(view);
                    }
                } else if (!display_origin || action == TAB_HIDE) {
                    selection = -1;
                }
                if (action == TAB_LEFT || action == TAB_RIGHT)
                    forward = action == TAB_LEFT ? left : right;
                if (action == TAB_Q || action == TAB_E)
                    p->key = action == TAB_Q ? 'Q' : 'E';
            }
            p->chord = TRUE;
            p->tap_until = p->exit_start = 0;
            p->swallowed = raw;
            memset(&state->Gamepad, 0, sizeof state->Gamepad);
            state->Gamepad.wButtons = forward;
            p->previous = raw;
            goto output;
        }
    } else {
        p->tabs = (Tabs){0};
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
