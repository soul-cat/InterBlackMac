#import <Foundation/Foundation.h>
#import <objc/runtime.h>

// 只比较两种公开查询结果，不改动正在运行的设备和配置。
void describeConfig(NSString *stage, const char *principal) {
    Class type = objc_lookUpClass(principal);
    NSBundle *byClass = type ? [NSBundle bundleForClass:type] : nil;
    CFBundleRef byName = CFBundleGetBundleWithIdentifier(CFSTR("com.apple.driver.AppleIntelICLGraphicsMTLDriver"));
    if (!byName || !byClass) {
        fprintf(stderr,"%s 未找到配置\n",stage.UTF8String);
        return;
    }
    NSURL *url = CFBridgingRelease(CFBundleCopyBundleURL(byName));
    NSDictionary *doc = (__bridge NSDictionary *)CFBundleGetInfoDictionary(byName);
    NSDictionary *policy = doc[@"MPSIntelPluginFeatureList"];
    NSDictionary *options = byClass.infoDictionary[@"MPSIntelPluginFeatureList"];
    BOOL matches = [byClass.bundleURL.path isEqualToString:url.path];
    fprintf(stderr,"%s 配置来源 %s，类与配置同路径 %d，总开关 %s，池化 %s，卷积 %s，类总开关 %s\n",
        stage.UTF8String, [url.path hasPrefix:@"/System/"] ? "系统包" : "独立包", matches,
        [policy[@"MPSIntelPluginEnable"] description].UTF8String ?: "缺失",
        [policy[@"MPSIntelCNNPoolingEnable"] description].UTF8String ?: "缺失",
        [policy[@"MPSIntelCNNConvolutionEnable"] description].UTF8String ?: "缺失",
        [options[@"MPSIntelPluginEnable"] description].UTF8String ?: "缺失");
}
