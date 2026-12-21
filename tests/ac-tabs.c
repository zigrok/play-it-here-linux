// cc -std=c11 -Wall -Wextra -Werror tests/ac-tabs.c -o /tmp/ac-tabs && /tmp/ac-tabs
#include "../tools/ac-tabs.h"
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)

int main(void) {
    // A burst of four taps while the game takes 400 ms to display each page.
    for (int direction = -1; direction <= 1; direction += 2) {
        Tabs tabs = {0};
        int page = 1, display = 0, target = 0, transitions = 0;
        unsigned due = 0;
        for (unsigned now = 0; now < 2000; now += 10) {
            if (due && now == due) {
                page = target;
                due = 0;
            }
            int press = now < 400 && now % 100 == 0 ? direction : 0;
            enum TabAction a = tab_step(&tabs, now, page, display, press);
            if (a == TAB_IDLE || due)
                continue;
            int current = display ? 4 : page;
            int expected = (current + direction + 3) % 4 + 1;
            transitions++;
            display = tabs.entering;
            if (a == TAB_Q || a == TAB_E) {
                target = a == TAB_E ? page % 3 + 1 : (page + 1) % 3 + 1;
                // Every step must request exactly one real native change,
                // even both entries to Display (drawn over Sound).
                CHECK(display == (expected == 4));
                CHECK(target == (display ? 2 : expected));
                due = now + 400;
            } else {
                CHECK(0);
            }
        }
        CHECK(transitions == 4 && page == 1 && !display);
    }
    Tabs t = {0};
    CHECK(tab_step(&t, 0, 1, 0, 1) == TAB_E);
    for (unsigned i = 100; i <= 400; i += 100)
        CHECK(tab_step(&t, i, 1, 0, 0) == TAB_IDLE);
    CHECK(tab_step(&t, 500, 1, 0, 0) == TAB_RIGHT);
    CHECK(tab_step(&t, 510, 2, 0, 0) == TAB_IDLE);
    CHECK(tab_step(&t, 520, 2, 1, -1) == TAB_E);
    CHECK(tab_step(&t, 900, 2, 0, 0) == TAB_IDLE);
    CHECK(tab_step(&t, 910, 2, 1, 1) == TAB_Q);
    // A quick acknowledgement must not trigger a late retry.
    t = (Tabs){0};
    CHECK(tab_step(&t, 0, 1, 0, 1) == TAB_E);
    CHECK(tab_step(&t, 32, 2, 0, 0) == TAB_IDLE);
    for (unsigned now = 48; now < 600; now += 16)
        CHECK(tab_step(&t, now, 2, 0, 0) == TAB_IDLE);
    CHECK(tab_step(&t, 610, 2, 0, -1) == TAB_Q);
    return 0;
}
