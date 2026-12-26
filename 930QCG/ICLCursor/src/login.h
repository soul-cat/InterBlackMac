#pragma once

#include "policy.h"

typedef struct {
    CursorState state;
    unsigned panel;
    bool isAsleep;
    unsigned char smooth;
} LoginSample;

typedef struct {
    bool (*read)(LoginSample *);
    bool (*change)(Action, unsigned char);
    void (*wait)(unsigned microseconds);
} LoginIO;

typedef enum { LOGIN_APPLIED, LOGIN_UNCHANGED, LOGIN_SKIPPED, LOGIN_FAILED } LoginResult;

enum {
    LOGIN_INTERVAL_US = 100000,
    LOGIN_MAX_SAMPLES = 81,
    LOGIN_SETTLE_US = 300000,
    LOGIN_CHECK_INTERVAL_US = 850000,
    LOGIN_CHECK_COUNT = 2,
    LOGIN_VERIFY_ATTEMPTS = 4
};

static inline bool isReadyPanel(LoginSample sample) {
    return sample.panel && sample.state.isOnConsole && sample.state.isSingleInternal &&
           !sample.isAsleep;
}

// 只在刚读到本次写入的倍率且仍在同一块内屏上时允许撤回。
static inline bool verifyLogin(LoginIO io, LoginSample before) {
    for (unsigned attempt = 0; attempt < LOGIN_VERIFY_ATTEMPTS; ++attempt) {
        LoginSample current = {0};
        if (attempt) io.wait(LOGIN_INTERVAL_US);
        if (!io.read(&current)) continue;
        if (!isReadyPanel(current) || current.panel != before.panel) return false;
        if (isEffective(current.state)) return true;
        if (current.state.scale != CURSOR_ZOOM) return false;
        if (attempt + 1 == LOGIN_VERIFY_ATTEMPTS)
            io.change(RESET, before.smooth);
    }
    return false;
}

static inline LoginResult applyLogin(LoginIO io, LoginSample before) {
    if (!io.change(ENABLE, before.smooth)) return LOGIN_FAILED;
    io.wait(LOGIN_SETTLE_US);
    if (!verifyLogin(io, before)) return LOGIN_FAILED;
    for (unsigned check = 0; check < LOGIN_CHECK_COUNT; ++check) {
        io.wait(LOGIN_CHECK_INTERVAL_US);
        if (!verifyLogin(io, before)) return LOGIN_FAILED;
    }
    return LOGIN_APPLIED;
}

static inline LoginResult runLogin(LoginIO io) {
    unsigned previousPanel = 0;
    for (unsigned index = 0; index < LOGIN_MAX_SAMPLES; ++index) {
        LoginSample current = {0};
        if (index) io.wait(LOGIN_INTERVAL_US);
        if (!io.read(&current) || !current.state.isOnConsole || !current.panel) {
            previousPanel = 0;
            continue;
        }
        if (!current.state.isSingleInternal) return LOGIN_SKIPPED;
        if (isEffective(current.state)) return LOGIN_UNCHANGED;
        if (current.state.scale == CURSOR_ZOOM) return LOGIN_FAILED;
        if (decide(APPLY, current.state) != ENABLE) return LOGIN_SKIPPED;
        if (current.isAsleep) {
            previousPanel = 0;
            continue;
        }
        if (current.panel == previousPanel) return applyLogin(io, current);
        previousPanel = current.panel;
    }
    return LOGIN_SKIPPED;
}
