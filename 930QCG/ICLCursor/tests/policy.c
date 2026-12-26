#include "../src/policy.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>

int main(void) {
    CursorState state = {.scale = NORMAL_ZOOM, .isSingleInternal = true,
                         .isHardware = true, .isOnConsole = true};
    assert(nextafterf(1.0f, 2.0f) == CURSOR_ZOOM);
    assert(decide(STATUS, state) == LEAVE && decide(RESTORE, state) == LEAVE);
    assert(decide(APPLY, state) == ENABLE);
    state.isSingleInternal = false;
    assert(decide(APPLY, state) == LEAVE);
    state.isSingleInternal = true;
    state.isZoomed = true;
    assert(decide(APPLY, state) == LEAVE);
    state.scale = 1.5;
    assert(decide(APPLY, state) == LEAVE && decide(RESTORE, state) == LEAVE);
    state.scale = CURSOR_ZOOM;
    assert(decide(APPLY, state) == LEAVE && decide(RESTORE, state) == RESET);
    assert(!isEffective(state));
    state.isHardware = false;
    assert(!isEffective(state));
    state.isComposited = true;
    assert(isEffective(state));
    state.isOnConsole = false;
    assert(decide(RESTORE, state) == LEAVE);
    state.scale = NORMAL_ZOOM;
    state.isZoomed = false;
    assert(decide(APPLY, state) == LEAVE);
    puts("倍率、单内屏、控制台、已有缩放、幂等和恢复判断均通过");
}
