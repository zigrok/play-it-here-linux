// English ANONYMOUS;CODE build 12151712, x86. Config's Squirrel script
// assigns m_menu_ct twice per tab switch, once per half of the transition.
// Resolve the loaded functions on menu entry. Never keep VM objects across
// visits or change the on-disk script, startMenuShow or the game clock.
static BOOL menu_read(DWORD address, void *out, SIZE_T size) {
    SIZE_T got;
    return ReadProcessMemory(GetCurrentProcess(), (void *)address, out, size, &got) && got == size;
}

static BOOL menu_name(DWORD string, const char *expected) {
    char name[48];
    size_t n = strlen(expected);
    DWORD header[7];
    return n < sizeof name && menu_read(string, header, sizeof header) && header[0] == 0x9d4420 &&
           header[5] == n && menu_read(string + sizeof header, name, n + 1) &&
           !memcmp(name, expected, n + 1);
}

static BOOL menu_timer(DWORD fn, BOOL loop, LONG **timer) {
    DWORD proto[24], literal[2], code[6];
    // Match source, function, instruction count and literal layout. The
    // immediate is bracketed by LOAD "m_menu_ct" and SET on the same object.
    DWORD count = loop ? 687 : 107, slot = loop ? 72 : 22, index = loop ? 550 : 97;
    if (!menu_read(fn, proto, sizeof proto) || proto[0] != 0x9d434c || proto[3] != 0x8000010 ||
        proto[5] != 0x8000010 || proto[23] != count || proto[13] != (loop ? 92 : 25) ||
        proto[14] != fn + sizeof proto + 8 * count ||
        !menu_name(proto[4], "rsc_project/script/config.nut") ||
        !menu_name(proto[6], loop ? "mainLoop" : "changePage") ||
        !menu_read(proto[14] + 8 * slot, literal, sizeof literal) || literal[0] != 0x8000010 ||
        !menu_name(literal[1], "m_menu_ct"))
        return FALSE;
    DWORD addr = fn + sizeof proto + 8 * index;
    if (!menu_read(addr, code, sizeof code) || code[0] != slot ||
        code[1] != (loop ? 0x501 : 0x601) || (code[2] != 16 && code[2] != 1) ||
        code[3] != (loop ? 0x602 : 0x702) || code[4] != 0 ||
        code[5] != (loop ? 0x605050d : 0x706060d))
        return FALSE;
    MEMORY_BASIC_INFORMATION region;
    if (!VirtualQuery((void *)addr, &region, sizeof region) || region.Protect != PAGE_READWRITE ||
        (addr & 3) || (SIZE_T)region.BaseAddress + region.RegionSize - addr < sizeof code)
        return FALSE;
    *timer = (LONG *)(addr + 8);
    return TRUE;
}

static BOOL quick_tabs(void) {
    static const BYTE vm_load[] = {0xff, 0x35, 0xd0, 0xae, 0xa2, 0x00};
    BYTE check[sizeof vm_load];
    DWORD vm, shared, node;
    if ((DWORD)GetModuleHandleW(NULL) != 0x400000 || !menu_read(0x41ae22, check, sizeof check) ||
        memcmp(check, vm_load, sizeof check) || !menu_read(0xa2aed0, &vm, 4) ||
        !menu_read(vm + 148, &shared, 4) || !menu_read(shared + 68, &node, 4))
        return FALSE;
    LONG *leave = NULL, *enter = NULL;
    // Walk only this VM's live objects, looking for the two Config closures.
    for (unsigned i = 0; node && i < 32768; i++) {
        DWORD item[10];
        if (!menu_read(node, item, sizeof item))
            break;
        // A coroutine stores its shared state after the VM stack fields.
        if (item[0] == 0x9d40f4 && !menu_read(node + 148, &item[5], 4))
            break;
        if (item[5] != shared)
            break;
        node = item[3];
        if (item[0] != 0x9d2708 || item[8] != 0x8002000)
            continue;
        if (!leave)
            menu_timer(item[9], FALSE, &leave);
        if (!enter)
            menu_timer(item[9], TRUE, &enter);
        if (leave && enter) {
            InterlockedCompareExchange(leave, 1, 16);
            InterlockedCompareExchange(enter, 1, 16);
            return TRUE;
        }
    }
    return FALSE;
}
