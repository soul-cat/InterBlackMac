#import "ICLPooling.h"
#import <sys/sysctl.h>

static NSString *const DRIVER_ID = @"com.apple.driver.AppleIntelICLGraphicsMTLDriver";
static NSString *const DRIVER_VERSION = @"24.0.5";
static const char OS_BUILD[] = "25G450";

BOOL ICLDriverMatches(id<MTLDevice> device) {
    char build[64] = {0};
    size_t length = sizeof(build);
    if (sysctlbyname("kern.osversion", build, &length, NULL, 0) || strcmp(build, OS_BUILD)) return NO;
    NSBundle *driver = [NSBundle bundleForClass:device.class];
    return [driver.bundleIdentifier isEqual:DRIVER_ID] &&
           [driver.infoDictionary[@"CFBundleVersion"] isEqual:DRIVER_VERSION];
}
