// Controller page changes for English Config. The fourth page is drawn over
// a native page, which can be any of Text (1), Sound (2) or Voice (3).
typedef struct {
    int steps[8], head, count;
    int from, direction, retry;
    unsigned sent, last_poll;
} Tabs;

enum TabAction { TAB_IDLE, TAB_SHOW, TAB_HIDE, TAB_LEFT, TAB_RIGHT, TAB_Q, TAB_E };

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
            // A native input during a transition can be ignored. Retry once
            // via the game's keyboard page binding, never after a page change.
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
        if (target == 4)
            return TAB_SHOW;
        if (target == page)
            return TAB_HIDE;
        t->from = page;
        t->direction = page % 3 + 1 == target ? 1 : -1;
        t->sent = now;
        t->retry = 0;
    }
    if (t->retry)
        return t->direction > 0 ? TAB_E : TAB_Q;
    return t->direction > 0 ? TAB_RIGHT : TAB_LEFT;
}
