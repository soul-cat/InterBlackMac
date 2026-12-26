#import "ICLPooling.h"
#import "ICLPort.h"

// 仅由本项目的宿主显式加载同目录模块，不注册系统驱动。
static ICLPortFunction *loadPort(void) {
    static CFBundleRef bundle;
    static ICLPortFunction *transform;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSURL *directory = NSBundle.mainBundle.executableURL.URLByDeletingLastPathComponent;
        NSURL *url = [directory URLByAppendingPathComponent:@"ICLShaderPort.bundle"];
        bundle = CFBundleCreate(NULL, (__bridge CFURLRef)url);
        if (!bundle) return;
        NSString *identity = (__bridge NSString *)CFBundleGetIdentifier(bundle);
        if (![identity isEqual:@"local.930qcg.ICLShaderPort"]) return;
        if (!CFBundleLoadExecutableAndReturnError(bundle, NULL)) return;
        transform = CFBundleGetFunctionPointerForName(bundle, CFSTR("ICLPortTransform"));
        if (transform) fprintf(stderr, "本进程已加载 %s，作用域为媒体分析九段\n", identity.UTF8String);
    });
    return transform;
}

const char *ICLShaderName(NSString *source) {
    ICLPortFunction *transform = loadPort();
    if (!transform || !source) return NULL;
    return transform(source.UTF8String, [source lengthOfBytesUsingEncoding:NSUTF8StringEncoding],
                     ICLPortMedia, NULL);
}

NSString *ICLShaderSource(id<MTLDevice> device, NSString *source, MTLLanguageVersion language) {
    if (language != MTLLanguageVersion2_1 || !ICLDriverMatches(device)) return source;
    ICLPortFunction *transform = loadPort();
    if (!transform || !source) return source;
    NSUInteger size = [source lengthOfBytesUsingEncoding:NSUTF8StringEncoding];
    char *bytes = NULL;
    if (!transform(source.UTF8String, size, ICLPortMedia, &bytes)) return source;
    NSString *updated = [[NSString alloc] initWithBytesNoCopy:bytes length:size
                                                    encoding:NSUTF8StringEncoding freeWhenDone:YES];
    return updated ?: source;
}
