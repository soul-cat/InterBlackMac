#pragma once

#include <float.h>
#include <stdbool.h>

#define VERIFIED_BUILD "25G450"
#define NORMAL_ZOOM 1.0
// WindowServer 使用单精度数，取大于 1 的最小可表示倍率。
#define CURSOR_ZOOM (NORMAL_ZOOM + FLT_EPSILON)

typedef enum { STATUS, APPLY, RESTORE } Operation;
typedef enum { LEAVE, ENABLE, RESET } Action;
typedef struct {
    double scale;
    bool isZoomed;
    bool isHardware;
    bool isComposited;
    bool isSingleInternal;
    bool isOnConsole;
} CursorState;

static inline Action decide(Operation operation, CursorState state) {
    if (!state.isOnConsole || operation == STATUS) return LEAVE;
    if (operation == RESTORE)
        return state.scale == CURSOR_ZOOM ? RESET : LEAVE;
    if (!state.isSingleInternal || state.isZoomed || state.scale != NORMAL_ZOOM)
        return LEAVE;
    return ENABLE;
}

static inline bool isEffective(CursorState state) {
    return state.scale == CURSOR_ZOOM && state.isZoomed &&
           !state.isHardware && state.isComposited;
}
