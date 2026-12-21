// Controller page changes for English Config. The fourth page is drawn over
// Sound (2) when cycling. Both neighbors (Text and Voice) can then enter
// and leave Display with a real page event and the game's own sound effect.
typedef struct {
    int steps[8], head, count;
    int from, direction, retry, entering;
    unsigned sent, last_poll;
} Tabs;

enum TabAction { TAB_IDLE, TAB_HIDE, TAB_LEFT, TAB_RIGHT, TAB_Q, TAB_E };

static enum TabAction tab_step(Tabs *t, unsigned now, int page, int display, int press) {
    if (now - t->last_poll > 200)
        *t = (Tabs){0};
    t->last_poll = now;
    if (press && t->count < 8) {
        t->steps[(t->head + t->count) % 8] = press;
        t->count++;
    }
    if (t->from) {
        unsigned age = now - t->sent;
        if (page != t->from) {
            // Wait one poll for the game to see a release between presses.
            t->from = 0;
            return TAB_IDLE;
        }
        if (age >= 500) {
            // Retry a missed page binding once through native input.
            // A confirmed page change always cancels the retry.
            if (t->retry) {
                *t = (Tabs){0};
                return TAB_IDLE;
            }
            t->sent = now;
            t->retry = 1;
        } else if (age >= 80)
            return TAB_IDLE;
    } else {
        if (!t->count)
            return TAB_IDLE;
        int step = t->steps[t->head];
        int target = ((display ? 4 : page) + step + 3) % 4 + 1;
        t->head = (t->head + 1) % 8;
        t->count--;
        t->entering = target == 4;
        if (t->entering)
            target = 2;
        if (target == page)
            return TAB_HIDE;
        t->from = page;
        t->direction = page % 3 + 1 == target ? 1 : -1;
        t->sent = now;
        t->retry = 0;
    }
    // The game can ignore shoulders from secondary XInput slots.
    // Its Q/E bindings work independently of the active controller slot.
    if (!t->retry)
        return t->direction > 0 ? TAB_E : TAB_Q;
    return t->direction > 0 ? TAB_RIGHT : TAB_LEFT;
}
