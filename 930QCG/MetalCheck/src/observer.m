#import "observer.h"
#import "ICLPooling.h"
#import <objc/runtime.h>
#import <stdatomic.h>
#import <unistd.h>

static atomic_uint attempts;
static atomic_uint failures;
static atomic_uint adapted;
static BOOL stopEarly;
static BOOL adaptSource;
static NSMutableDictionary<NSString *, NSNumber *> *counts;
static const unsigned ERROR_LIMIT = 3;
static const unsigned DIAGNOSTIC_LIMIT = 1300;
static const int EARLY_STOP = 12;

void printSummary(void) {
    @synchronized (counts) {
        for (NSString *kernel in counts)
            fprintf(stderr, "着色器 %s 请求 %u\n", kernel.UTF8String, counts[kernel].unsignedIntValue);
    }
    fprintf(stderr, "本进程源码编译请求 %u，失败 %u，改用向量构造 %u\n",
            atomic_load(&attempts), atomic_load(&failures), atomic_load(&adapted));
}

BOOL verifiedCounts(unsigned expected) {
    return expected && atomic_load(&attempts) == expected &&
           atomic_load(&adapted) == expected && atomic_load(&failures) == 0;
}

static NSString *adaptShader(id<MTLDevice> device, NSString *source, MTLCompileOptions *options) {
    const char *name = ICLShaderName(source);
    if (name) {
        NSString *kernel = [NSString stringWithUTF8String:name];
        @synchronized (counts) {
            counts[kernel] = @(counts[kernel].unsignedIntValue + 1);
        }
    }
    if (!adaptSource) return source;
    NSString *updated = ICLShaderSource(device, source, options.languageVersion);
    if (updated != source) atomic_fetch_add(&adapted, 1);
    return updated;
}

static void logFailure(NSError *error, NSString *source, MTLCompileOptions *options) {
    unsigned count = atomic_fetch_add(&failures, 1) + 1;
    if (count > ERROR_LIMIT) return;
    NSString *message = error.localizedDescription ?: @"无详细信息";
    NSString *brief = [message substringToIndex:MIN(message.length, DIAGNOSTIC_LIMIT)];
    fprintf(stderr, "失败 %u，源码长度 %lu，语言版本 %lu，%s %ld\n%s\n",
            count, (unsigned long)source.length, (unsigned long)options.languageVersion,
            (error.domain ?: @"未知错误域").UTF8String, (long)error.code, brief.UTF8String);
    if (count == 1) {
        for (NSString *frame in [NSThread callStackSymbols]) {
            if ([frame containsString:@"0x"]) fprintf(stderr, "%.172s\n", frame.UTF8String);
        }
    }
    if (stopEarly && count == ERROR_LIMIT) {
        printSummary();
        _exit(EARLY_STOP);
    }
}

// 只观察本工具自己创建的实例所属类，默认不改变编译内容。
static void observeSynchronous(Class target) {
    SEL selector = @selector(newLibraryWithSource:options:error:);
    Method method = class_getInstanceMethod(target, selector);
    if (!method) return;
    typedef void *(*Compile)(id, SEL, NSString *, MTLCompileOptions *, NSError **);
    Compile original = (Compile)method_getImplementation(method);
    IMP trace = imp_implementationWithBlock(^void *(id device, NSString *source,
                                                   MTLCompileOptions *options, NSError **error) {
        NSError *diagnostic = nil;
        atomic_fetch_add(&attempts, 1);
        void *library = original(device, selector, adaptShader(device, source, options), options, &diagnostic);
        if (error) *error = diagnostic;
        if (!library) logFailure(diagnostic, source, options);
        return library;
    });
    class_replaceMethod(target, selector, trace, method_getTypeEncoding(method));
}

static void observeAsync(Class target) {
    SEL selector = @selector(newLibraryWithSource:options:completionHandler:);
    Method method = class_getInstanceMethod(target, selector);
    if (!method) return;
    typedef void (^Completion)(id<MTLLibrary>, NSError *);
    typedef void (*Compile)(id, SEL, NSString *, MTLCompileOptions *, Completion);
    Compile original = (Compile)method_getImplementation(method);
    IMP trace = imp_implementationWithBlock(^(id device, NSString *source,
                                             MTLCompileOptions *options, Completion completion) {
        atomic_fetch_add(&attempts, 1);
        original(device, selector, adaptShader(device, source, options), options, ^(id<MTLLibrary> library, NSError *error) {
            if (!library) logFailure(error, source, options);
            if (completion) completion(library, error);
        });
    });
    class_replaceMethod(target, selector, trace, method_getTypeEncoding(method));
}

void observeDevice(id<MTLDevice> device, BOOL shouldStopEarly, BOOL shouldAdapt) {
    stopEarly = shouldStopEarly;
    counts = [NSMutableDictionary dictionary];
    adaptSource = shouldAdapt && ICLDriverMatches(device);
    if (shouldAdapt && !adaptSource) fputs("构建或驱动不匹配，未启用转换\n", stderr);
    observeSynchronous(object_getClass(device));
    observeAsync(object_getClass(device));
}
