// cc -std=c11 -Wall -Wextra -Werror tests/ac-display.c -o /tmp/ac-display && /tmp/ac-display
#include "../tools/ac-display.h"
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)

int main(void) {
    DisplayFocus focus = {0, 2};
    CHECK(adjust_display(&focus, 0, 1, 0) == 0 && !focus.size_row);
    int preset = adjust_display(&focus, 0, 0, 1);
    CHECK(preset == 2 && !focus.size_row);
    CHECK(adjust_display(&focus, preset, 1, 0) == preset && focus.size_row);
    for (int i = 0; i < 3; i++) {
        int previous = preset;
        preset = adjust_display(&focus, preset, 0, 1);
        CHECK(preset == previous % 3 + 1);
        CHECK(adjust_display(&focus, preset, 0, -1) == previous);
        CHECK(adjust_display(&focus, previous, 0, 1) == preset);
        CHECK(adjust_display(&focus, preset, 1, 0) == preset && !focus.size_row);
        CHECK(adjust_display(&focus, preset, 0, -1) == 0);
        CHECK(adjust_display(&focus, 0, 0, 1) == preset);
        CHECK(adjust_display(&focus, preset, 1, 0) == preset && focus.size_row);
    }
    return 0;
}
