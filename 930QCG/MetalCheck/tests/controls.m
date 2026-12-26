#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <dlfcn.h>
#import "../src/observer.h"

static NSString *const INTEL_DOMAIN = @"com.apple.driver.mtl.intel";
static NSString *const INTEL_FLAG = @"_kIntelMtlExFtrMPSPluginEnable";
static NSString *const INTEL_BUNDLE = @"com.apple.driver.AppleIntelICLGraphicsMTLDriver";
static NSString *const POOL_FLAG = @"MPSIntelCNNPoolingEnable";

static void showDriverSettings(void) {
    NSDictionary *settings = [[NSUserDefaults standardUserDefaults] persistentDomainForName:INTEL_DOMAIN];
    CFPropertyListRef readback = CFPreferencesCopyValue((__bridge CFStringRef)INTEL_FLAG,
        (__bridge CFStringRef)INTEL_DOMAIN, kCFPreferencesCurrentUser, kCFPreferencesAnyHost);
    id setting = CFBridgingRelease(readback);
    NSString *value = [settings[INTEL_FLAG] description] ?: @"未设置";
    NSString *actual = [setting description] ?: @"未设置";
    fprintf(stderr, "驱动域 NS=%s CF=%s\n", value.UTF8String, actual.UTF8String);
}

static void showFeatures(id<MTLDevice> device) {
    NSBundle *bundle = [NSBundle bundleWithIdentifier:INTEL_BUNDLE];
    NSDictionary *options = bundle.infoDictionary[@"MPSIntelPluginFeatureList"];
    NSString *pool = [options[POOL_FLAG] description] ?: @"无";
    NSString *plugin = [options[@"MPSIntelPluginEnable"] description] ?: @"无";
    fprintf(stderr, "设备 %s，驱动声明插件=%s 池化=%s\n", device.name.UTF8String,
            plugin.UTF8String, pool.UTF8String);
    if (!bundle.executablePath) return;
    void *handle = dlopen(bundle.executablePath.fileSystemRepresentation, RTLD_NOLOAD | RTLD_LAZY);
    if (!handle) return;
    bool (*isPluginOn)(void) = dlsym(handle, "_Z23isMPSIntelPluginEnabledv");
    bool (*isPoolingOn)(void) = dlsym(handle, "_Z26isMPSIntelCNNPoolingEnablev");
    if (isPluginOn && isPoolingOn)
        fprintf(stderr, "驱动读回插件=%d 池化=%d\n", isPluginOn(), isPoolingOn());
    dlclose(handle);
}

int main(void) {
    @autoreleasepool {
        showDriverSettings();
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) return EXIT_FAILURE;
        showFeatures(device);
        observeDevice(device, NO, NO);
        int result = checkPooling(device);
        printSummary();
        return result;
    }
}
