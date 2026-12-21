// The launcher persists one preset: 0 fullscreen, 1..3 window sizes.
// The menu edits mode and size separately without changing the file format.
typedef struct {
    int size_row;
    int window_size;
} DisplayFocus;

static int adjust_display(DisplayFocus *focus, int preset, int vertical, int horizontal) {
    if (vertical)
        focus->size_row = preset && !focus->size_row;
    if (!horizontal)
        return preset;
    if (!focus->size_row)
        return preset ? 0 : focus->window_size;
    focus->window_size = 1 + (preset - 1 + horizontal + 3) % 3;
    return focus->window_size;
}
