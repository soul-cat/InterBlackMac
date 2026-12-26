#include "login.h"
#include <CoreGraphics/CoreGraphics.h>
#include <dlfcn.h>
#include <os/log.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/sysctl.h>
#include <unistd.h>

typedef uint32_t Connection;
typedef unsigned char Flag;
typedef struct {
    Connection (*connect)(void);
    CGError (*readZoom)(Connection, CGPoint *, double *, Flag *);
    CGError (*writeZoom)(Connection, const CGPoint *, double, Flag, Flag, double);
    CGError (*zoomStatus)(Connection, Flag *);
    bool (*hardware)(void);
    boolean_t (*inFramebuffer)(void);
} Graphics;

static Graphics graphics;
static Connection connection;
static const useconds_t SETTLE_US = 300000;

static bool isVerifiedBuild(void) {
    char version[64] = {0};
    size_t length = sizeof(version);
    return sysctlbyname("kern.osversion", version, &length, NULL, 0) == 0 &&
           strcmp(version, VERIFIED_BUILD) == 0;
}

static bool loadInterfaces(void) {
    graphics.connect = dlsym(RTLD_DEFAULT, "CGSMainConnectionID");
    graphics.readZoom = dlsym(RTLD_DEFAULT, "CGSGetZoomParameters");
    graphics.writeZoom = dlsym(RTLD_DEFAULT, "CGSSetZoomParameters");
    graphics.zoomStatus = dlsym(RTLD_DEFAULT, "CGSIsZoomed");
    graphics.hardware = dlsym(RTLD_DEFAULT, "CGSHardwareCursorActive");
    graphics.inFramebuffer = dlsym(RTLD_DEFAULT, "CGCursorIsDrawnInFramebuffer");
    return graphics.connect && graphics.readZoom && graphics.writeZoom &&
           graphics.zoomStatus && graphics.hardware && graphics.inFramebuffer;
}

static bool isOnConsole(bool requireLogin) {
    CFDictionaryRef session = CGSessionCopyCurrentDictionary();
    if (!session) return false;
    bool isActive = CFDictionaryGetValue(session, kCGSessionOnConsoleKey) == kCFBooleanTrue;
    if (requireLogin && CFDictionaryGetValue(session, kCGSessionLoginDoneKey) != kCFBooleanTrue)
        isActive = false;
    CFRelease(session);
    return isActive;
}

static bool readPanel(LoginSample *sample) {
    enum { DISPLAY_LIMIT = 2 };
    CGDirectDisplayID screens[DISPLAY_LIMIT];
    uint32_t count = 0;
    if (CGGetOnlineDisplayList(DISPLAY_LIMIT, screens, &count) || !count) return false;
    sample->panel = CGMainDisplayID();
    if (!sample->panel) return false;
    sample->isAsleep = CGDisplayIsAsleep(sample->panel);
    sample->state.isSingleInternal = count == 1 && screens[0] == sample->panel &&
        CGDisplayIsBuiltin(sample->panel) && !CGDisplayIsInMirrorSet(sample->panel);
    return true;
}

static bool readSnapshot(LoginSample *snapshot, bool atLogin) {
    if (!connection) connection = graphics.connect();
    if (!connection) return false;
    Flag isZoomed = 0;
    CGPoint center = CGPointZero;
    CursorState *state = &snapshot->state;
    if (graphics.readZoom(connection, &center, &state->scale, &snapshot->smooth) ||
        graphics.zoomStatus(connection, &isZoomed)) return false;
    if (!readPanel(snapshot)) return false;
    state->isZoomed = isZoomed;
    state->isOnConsole = isOnConsole(atLogin);
    state->isHardware = graphics.hardware();
    state->isComposited = graphics.inFramebuffer();
    if (atLogin) return true;
    printf("控制台=%d 单内屏=%d 熄屏=%d 缩放=%.16g 缩放开启=%d 硬件光标=%d 桌面合成=%d\n",
           state->isOnConsole, state->isSingleInternal, snapshot->isAsleep,
           state->scale, state->isZoomed, state->isHardware, state->isComposited);
    return true;
}

static bool changeZoom(Action action, Flag smooth) {
    CGRect panel = CGDisplayBounds(CGMainDisplayID());
    CGPoint center = CGPointMake(CGRectGetMidX(panel), CGRectGetMidY(panel));
    const CGPoint *focus = action == ENABLE ? &center : NULL;
    double scale = action == ENABLE ? CURSOR_ZOOM : NORMAL_ZOOM;
    // 最后两个参数分别禁止移动指针和缩放动画。
    CGError error = graphics.writeZoom(connection, focus, scale, smooth, 0, 0.0);
    if (error) fprintf(stderr, "切换失败，系统返回 %d\n", error);
    return error == kCGErrorSuccess;
}

static bool readLoginSample(LoginSample *sample) {
    return readSnapshot(sample, true);
}

static void waitForDisplay(unsigned microseconds) {
    usleep(microseconds);
}

static int handleLogin(void) {
    LoginIO io = {readLoginSample, changeZoom, waitForDisplay};
    LoginResult outcome = runLogin(io);
    switch (outcome) {
        case LOGIN_APPLIED: os_log(OS_LOG_DEFAULT, "已切换并复核软件光标"); break;
        case LOGIN_UNCHANGED: os_log(OS_LOG_DEFAULT, "软件光标已生效，保留现状"); break;
        case LOGIN_SKIPPED: os_log(OS_LOG_DEFAULT, "登录或显示条件不符，已跳过"); break;
        case LOGIN_FAILED:
            os_log_error(OS_LOG_DEFAULT, "未能确认登录后的软件光标状态");
            return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}

static int run(Operation operation) {
    LoginSample before = {0}, after = {0};
    if (!readSnapshot(&before, false)) return EXIT_FAILURE;
    Action action = decide(operation, before.state);
    if (action == LEAVE) {
        if (operation == APPLY && before.state.scale == CURSOR_ZOOM)
            return isEffective(before.state) ? EXIT_SUCCESS : EXIT_FAILURE;
        puts("保留现状");
        return EXIT_SUCCESS;
    }
    if (!changeZoom(action, before.smooth)) return EXIT_FAILURE;
    usleep(SETTLE_US);
    if (!readSnapshot(&after, false)) return EXIT_FAILURE;
    if (action == RESET)
        return after.state.scale == NORMAL_ZOOM && !after.state.isZoomed ? EXIT_SUCCESS : EXIT_FAILURE;
    if (isEffective(after.state)) return EXIT_SUCCESS;
    fputs("未确认软件光标，仅在本次倍率仍生效时撤回\n", stderr);
    if (decide(RESTORE, after.state) == RESET && !changeZoom(RESET, before.smooth))
        fputs("恢复缩放失败\n", stderr);
    return EXIT_FAILURE;
}

int main(int argc, char **argv) {
    if (argc != 2) return EXIT_FAILURE;
    Operation operation;
    bool atLogin = strcmp(argv[1], "--login") == 0;
    if (strcmp(argv[1], "--status") == 0) operation = STATUS;
    else if (atLogin) operation = APPLY;
    else if (strcmp(argv[1], "--apply") == 0) operation = APPLY;
    else if (strcmp(argv[1], "--restore") == 0) operation = RESTORE;
    else return EXIT_FAILURE;
    if (!isVerifiedBuild() || !loadInterfaces()) {
        fputs("系统版本或图形接口不匹配，已跳过\n", stderr);
        return EXIT_FAILURE;
    }
    return atLogin ? handleLogin() : run(operation);
}
