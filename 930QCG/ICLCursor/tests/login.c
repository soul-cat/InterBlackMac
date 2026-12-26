#include "../src/login.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

enum { MAX_READS = 256, MAX_CHANGES = 4, MAX_EVENTS = 128 };
enum { FIRST_CHECK_MIN_US = 250000, FIRST_CHECK_MAX_US = 400000 };
enum { FINAL_CHECK_MIN_US = 1900000, FINAL_CHECK_MAX_US = 2100000 };
enum { PANEL_A = 7, PANEL_B = 8, MAX_WAIT_US = 9000000 };
static const double CUSTOM_ZOOM = 1.5;

typedef struct {
    bool succeeds;
    LoginSample sample;
} ReadEvent;

typedef struct {
    ReadEvent events[MAX_EVENTS];
    unsigned eventCount;
    unsigned eventIndex;
    unsigned readCount;
    unsigned long long readAt[MAX_READS];
    Action changes[MAX_CHANGES];
    unsigned char smooth[MAX_CHANGES];
    unsigned changeReadCount[MAX_CHANGES];
    unsigned changeCount;
    bool changeSucceeds;
    unsigned long long elapsed;
    unsigned long long changeAt;
} FakeIO;

static FakeIO fake;

static LoginSample readySample(unsigned panel) {
    LoginSample sample = {0};
    sample.panel = panel;
    sample.state.scale = NORMAL_ZOOM;
    sample.state.isSingleInternal = true;
    sample.state.isOnConsole = true;
    return sample;
}

static LoginSample activeSample(unsigned panel) {
    LoginSample sample = readySample(panel);
    sample.state.scale = CURSOR_ZOOM;
    sample.state.isZoomed = true;
    sample.state.isComposited = true;
    return sample;
}

static void resetFake(void) {
    memset(&fake, 0, sizeof(fake));
    fake.changeSucceeds = true;
}

static void addRead(bool succeeds, LoginSample sample) {
    assert(fake.eventCount < MAX_EVENTS);
    fake.events[fake.eventCount++] = (ReadEvent){succeeds, sample};
}

static bool fakeRead(LoginSample *sample) {
    assert(fake.eventCount > 0 && fake.readCount < MAX_READS);
    unsigned index = fake.eventIndex;
    if (index >= fake.eventCount) index = fake.eventCount - 1;
    ReadEvent event = fake.events[index];
    if (fake.eventIndex < fake.eventCount) ++fake.eventIndex;
    if (fake.readCount < MAX_READS) fake.readAt[fake.readCount] = fake.elapsed;
    ++fake.readCount;
    if (event.succeeds) *sample = event.sample;
    return event.succeeds;
}

static bool fakeChange(Action action, unsigned char smooth) {
    assert(fake.changeCount < MAX_CHANGES);
    fake.changes[fake.changeCount] = action;
    fake.smooth[fake.changeCount++] = smooth;
    fake.changeReadCount[fake.changeCount - 1] = fake.readCount;
    fake.changeAt = fake.elapsed;
    return fake.changeSucceeds;
}

static void fakeWait(unsigned microseconds) {
    fake.elapsed += microseconds;
}

static LoginResult runFake(void) {
    LoginIO io = {.read = fakeRead, .change = fakeChange, .wait = fakeWait};
    return runLogin(io);
}

static bool hasReadBetween(unsigned long long start, unsigned long long end) {
    for (unsigned i = 0; i < fake.readCount && i < MAX_READS; ++i)
        if (fake.readAt[i] >= fake.changeAt + start &&
            fake.readAt[i] <= fake.changeAt + end) return true;
    return false;
}

static void testAppliedAndVerified(void) {
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    addRead(true, activeSample(PANEL_A));
    assert(runFake() == LOGIN_APPLIED);
    assert(fake.changeCount == 1 && fake.changes[0] == ENABLE);
    assert(hasReadBetween(FIRST_CHECK_MIN_US, FIRST_CHECK_MAX_US));
    assert(hasReadBetween(FINAL_CHECK_MIN_US, FINAL_CHECK_MAX_US));
}

static void testUnchangedAndSkipped(void) {
    resetFake();
    addRead(true, activeSample(PANEL_A));
    assert(runFake() == LOGIN_UNCHANGED && fake.changeCount == 0);
    resetFake();
    LoginSample sample = readySample(PANEL_A);
    sample.state.scale = CUSTOM_ZOOM;
    addRead(true, sample);
    assert(runFake() == LOGIN_SKIPPED && fake.changeCount == 0);
    resetFake();
    sample = readySample(PANEL_A);
    sample.state.isSingleInternal = false;
    addRead(true, sample);
    assert(runFake() == LOGIN_SKIPPED && fake.changeCount == 0);
}

static void testReadinessTimeouts(void) {
    LoginSample sample = readySample(PANEL_A);
    resetFake();
    addRead(false, sample);
    assert(runFake() == LOGIN_SKIPPED && fake.changeCount == 0);
    assert(fake.elapsed > 0 && fake.elapsed < MAX_WAIT_US);
    resetFake();
    sample.state.isOnConsole = false;
    addRead(true, sample);
    assert(runFake() == LOGIN_SKIPPED && fake.changeCount == 0);
    resetFake();
    sample = readySample(PANEL_A);
    sample.isAsleep = true;
    addRead(true, sample);
    assert(runFake() == LOGIN_SKIPPED && fake.changeCount == 0);
}

static void testPanelIdentityMustRepeat(void) {
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_B));
    addRead(true, readySample(PANEL_B));
    addRead(true, activeSample(PANEL_B));
    assert(runFake() == LOGIN_APPLIED && fake.changeCount == 1);
    assert(fake.changes[0] == ENABLE);
    assert(fake.changeReadCount[0] >= 3);
}

static void testTransientReadFailureRecovers(void) {
    resetFake();
    LoginSample sample = readySample(PANEL_A);
    addRead(false, sample);
    addRead(true, sample);
    addRead(true, sample);
    addRead(true, activeSample(PANEL_A));
    assert(runFake() == LOGIN_APPLIED && fake.changeCount == 1);
    assert(fake.changeReadCount[0] >= 3);
}

static void testWriteFailureAndConservativeRollback(void) {
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    fake.changeSucceeds = false;
    assert(runFake() == LOGIN_FAILED && fake.changeCount == 1);
    assert(fake.changes[0] == ENABLE);
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    LoginSample sample = readySample(PANEL_A);
    sample.state.scale = CURSOR_ZOOM;
    sample.state.isZoomed = true;
    sample.state.isHardware = true;
    addRead(true, sample);
    assert(runFake() == LOGIN_FAILED && fake.changeCount == 2);
    assert(fake.changes[0] == ENABLE && fake.changes[1] == RESET);
}

static void testNeverResetWithoutFreshOwnedScale(void) {
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    LoginSample sample = readySample(PANEL_A);
    sample.state.scale = CUSTOM_ZOOM;
    addRead(true, sample);
    assert(runFake() == LOGIN_FAILED && fake.changeCount == 1);
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    addRead(false, readySample(PANEL_A));
    assert(runFake() == LOGIN_FAILED && fake.changeCount == 1);
}

static void testNoRollbackAfterSessionOrPanelLoss(void) {
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    LoginSample sample = readySample(PANEL_B);
    sample.state.scale = CURSOR_ZOOM;
    addRead(true, sample);
    assert(runFake() == LOGIN_FAILED && fake.changeCount == 1);
    assert(fake.changes[0] == ENABLE);
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    sample = readySample(PANEL_A);
    sample.state.scale = CURSOR_ZOOM;
    sample.state.isOnConsole = false;
    addRead(true, sample);
    assert(runFake() == LOGIN_FAILED && fake.changeCount == 1);
    assert(fake.changes[0] == ENABLE);
}

static void testDoNotReapplyAfterModeLoss(void) {
    resetFake();
    addRead(true, readySample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    addRead(true, activeSample(PANEL_A));
    addRead(true, readySample(PANEL_A));
    assert(runFake() == LOGIN_FAILED && fake.changeCount == 1);
    assert(fake.changes[0] == ENABLE);
}

int main(void) {
    testAppliedAndVerified();
    testUnchangedAndSkipped();
    testReadinessTimeouts();
    testPanelIdentityMustRepeat();
    testTransientReadFailureRecovers();
    testWriteFailureAndConservativeRollback();
    testNeverResetWithoutFreshOwnedScale();
    testNoRollbackAfterSessionOrPanelLoss();
    testDoNotReapplyAfterModeLoss();
    puts("登录策略模拟通过");
}
