#import <CommonCrypto/CommonDigest.h>
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <dlfcn.h>
#import <libproc.h>
#import <mach-o/dyld.h>
#import <mach-o/loader.h>
#import <objc/runtime.h>
#import <sys/stat.h>
#import <sys/sysctl.h>
#import <stdatomic.h>
#import <unistd.h>
#import <uuid/uuid.h>
#import <Vision/Vision.h>
#import "../src/observer.h"

int checkDriverMath(id<MTLDevice> device);
#ifdef ICL_CONFIG_CHECK
void describeConfig(NSString *stage, const char *principal);
#endif

// 限定本轮原始 ICL 样本。只观察本进程，不修改类、驱动选择或环境变量。
static NSString *const BUNDLE = @"AppleIntelICLGraphicsMTLDriver.bundle";
static NSString *const PROGRAM = @"Contents/MacOS/AppleIntelICLGraphicsMTLDriver";
static NSString *const EXTERNAL = @"/Library/GPUBundles/AppleIntelICLGraphicsMTLDriver.bundle/Contents/MacOS/AppleIntelICLGraphicsMTLDriver";
static NSString *const SYSTEM_DIR = @"/System/Library/Extensions";
static const char UUID_TARGET[] = "455229FE-6C7B-3F38-8115-9634D9A1A0D5";
static const char DIGEST[] = "117a1f675034544b9db56379b6d0ae17271186dfd36f719844c17726d297befb";
static const char TRIAL_DIGEST[] = "8f105c499c244e20ad231a23efe3b53708251d8fe96e8bb2cf05261273d2de0b";
static const char DENSE_DIGEST[] = "68911c08df09c8d944c3ddff4160d5c3deb8853d5319afa784cc2c0d37e11721";
static const char BUILD[] = "25G450";
static const char PRINCIPAL[] = "MTLIGAccelDevice";
enum { TIMEOUT = 100, MISMATCH = 2, REFUSED = 3, WRONG_IMAGE = 4, WRONG_DEVICE = 5, SIDE = 320 };
static atomic_uint images;
static uuid_t expectedUUID;

static BOOL matchesFile(NSString *path, NSString *mode) {
    NSData *bytes = [NSData dataWithContentsOfFile:path options:NSDataReadingMappedIfSafe error:NULL];
    if (!bytes.length || bytes.length > UINT32_MAX) return NO;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes.bytes, (CC_LONG)bytes.length, digest);
    char text[sizeof(DIGEST)];
    for (size_t i = 0; i < sizeof(digest); i++)
        snprintf(text + 2 * i, 3, "%02x", digest[i]);
    const char *expected = [mode isEqual:@"trial"] ? TRIAL_DIGEST : DIGEST;
    if ([mode isEqual:@"dense"]) expected = DENSE_DIGEST;
    return strcmp(text, expected) == 0;
}

static BOOL sameFile(const char *a, const char *b) {
    struct stat x, y;
    if (!a || !b || stat(a, &x) || stat(b, &y)) return NO;
    return x.st_dev == y.st_dev && x.st_ino == y.st_ino;
}

static BOOL matchesUUID(const struct mach_header *header) {
    if (!header || header->magic != MH_MAGIC_64) return NO;
    const struct mach_header_64 *h = (const void *)header;
    const struct load_command *lc = (const void *)(h + 1);
    for (uint32_t i = 0; i < h->ncmds; i++) {
        if (lc->cmd == LC_UUID)
            return uuid_compare(((const struct uuid_command *)lc)->uuid, expectedUUID) == 0;
        lc = (const void *)((const char *)lc + lc->cmdsize);
    }
    return NO;
}

static void added(const struct mach_header *header, intptr_t slide) {
    (void)slide;
    if (matchesUUID(header)) atomic_fetch_add(&images, 1);
}

static void removed(const struct mach_header *header, intptr_t slide) {
    (void)slide;
    if (matchesUUID(header)) atomic_fetch_sub(&images, 1);
}

static unsigned countICL(void) {
    return atomic_load(&images);
}

static BOOL verifyClass(Class cls, NSString *path, BOOL disk) {
    Dl_info info = {0};
    if (!cls || !dladdr((__bridge const void *)cls, &info)) return NO;
    const struct mach_header *header = info.dli_fbase;
    char backing[PROC_PIDPATHINFO_MAXSIZE] = {0};
    int size = proc_regionfilename(getpid(), (uintptr_t)header, backing, sizeof(backing));
    BOOL cached = (header->flags & MH_DYLIB_IN_CACHE) != 0;
    const char *origin = class_getImageName(cls);
    const char *expected = path.fileSystemRepresentation;
    fprintf(stderr, "类 %s，来自缓存 %d，映像匹配 %d，同 UUID 映像数 %u\n",
            class_getName(cls), cached, matchesUUID(header), countICL());
    fprintf(stderr, "类所属文件 %s，映射文件 %s\n", origin ?: "未知", size > 0 ? backing : "未知");
    if (!origin || !matchesUUID(header) || countICL() != 1 || (disk && cached)) return NO;
    if (disk) return size > 0 && sameFile(origin, expected) && sameFile(info.dli_fname, expected) &&
        sameFile(backing, expected);
    if (cached) return !strcmp(origin, expected) && !strcmp(info.dli_fname, expected);
    const char *external = EXTERNAL.fileSystemRepresentation;
    return size > 0 && sameFile(origin, external) && sameFile(info.dli_fname, external) &&
        sameFile(backing, external);
}

static BOOL openDriver(NSString *mode, NSString *path) {
    if ([mode isEqual:@"disk"] || [mode isEqual:@"cache"]) {
        void *handle = dlopen(path.fileSystemRepresentation, RTLD_NOW | RTLD_LOCAL);
        if (!handle) fprintf(stderr, "加载失败 %.450s\n", dlerror() ?: "未知");
        return handle != NULL;
    }
    NSString *directory = [path substringToIndex:path.length - PROGRAM.length - 1];
    NSBundle *bundle = [NSBundle bundleWithPath:directory];
    NSError *error = nil;
    BOOL ok = [bundle loadAndReturnError:&error];
    if (!ok) fprintf(stderr, "包加载失败 %.420s\n", error.localizedDescription.UTF8String ?: "未知");
    return ok;
}

static BOOL inspectImplementation(Class cls, SEL method) {
    Method entry = class_getInstanceMethod(cls, method);
    Dl_info owner = {0}, code = {0};
    if (!entry || !dladdr((__bridge const void *)cls, &owner)) return NO;
    if (!dladdr((const void *)method_getImplementation(entry), &code)) return NO;
    BOOL matches = owner.dli_fbase == code.dli_fbase;
    fprintf(stderr, "%s 所属映像 %s，设备类同源 %d\n", sel_getName(method),
            strrchr(code.dli_fname, '/') ? strrchr(code.dli_fname, '/') + 1 : code.dli_fname, matches);
    return matches;
}

static int checkMask(void) {
    CVPixelBufferRef frame = NULL;
    NSDictionary *attributes = @{(__bridge NSString *)kCVPixelBufferIOSurfacePropertiesKey:@{}};
    CVReturn status = CVPixelBufferCreate(NULL, SIDE, SIDE, kCVPixelFormatType_32BGRA,
                                         (__bridge CFDictionaryRef)attributes, &frame);
    if (status != kCVReturnSuccess || !frame) return EXIT_FAILURE;
    if (CVPixelBufferLockBaseAddress(frame, 0) != kCVReturnSuccess) {
        CVPixelBufferRelease(frame);
        return EXIT_FAILURE;
    }
    memset(CVPixelBufferGetBaseAddress(frame), 0, CVPixelBufferGetBytesPerRow(frame) * SIDE);
    CVPixelBufferUnlockBaseAddress(frame, 0);
    VNRequest *request = [VNGenerateForegroundInstanceMaskRequest new];
    VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCVPixelBuffer:frame options:@{}];
    NSError *error = nil;
    BOOL ok = [handler performRequests:@[request] error:&error];
    CVPixelBufferRelease(frame);
    fprintf(stderr, "空白图像，前景分割请求成功 %d，结果 %lu\n", ok, request.results.count);
    if (error) fprintf(stderr, "%.220s\n", error.localizedDescription.UTF8String);
    return ok && !error && !request.results.count ? EXIT_SUCCESS : EXIT_FAILURE;
}

static int checkDefault(NSString *path, BOOL disk, NSString *work) {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (!device) return WRONG_DEVICE;
#ifdef ICL_CONFIG_CHECK
    describeConfig(@"创建设备后", PRINCIPAL);
#endif
    fprintf(stderr, "默认设备 %s，注册号 %llu\n", device.name.UTF8String, device.registryID);
    Class cls = object_getClass(device);
    if (!verifyClass(cls, path, disk)) return WRONG_DEVICE;
    BOOL queue = inspectImplementation(cls, @selector(newCommandQueue));
    BOOL buffer = inspectImplementation(cls, @selector(newBufferWithLength:options:));
    BOOL compiler = inspectImplementation(cls, @selector(newLibraryWithSource:options:error:));
    if (!queue && !buffer && !compiler) return WRONG_DEVICE;
    int rc = EXIT_SUCCESS;
    if ([work isEqual:@"pool"]) rc = checkPooling(device);
    if ([work isEqual:@"math"]) rc = checkDriverMath(device);
    if ([work isEqual:@"mask"]) rc = checkMask();
#ifdef ICL_CONFIG_CHECK
    describeConfig(@"任务完成后", PRINCIPAL);
#endif
    return countICL() == 1 ? rc : WRONG_IMAGE;
}

static int runProbe(NSString *mode, NSString *work) {
    BOOL native = [mode isEqual:@"native"];
    BOOL trial = [mode isEqual:@"trial"] || [mode isEqual:@"dense"];
    BOOL disk = !native && ![mode isEqual:@"cache"];
    NSString *directory = NSBundle.mainBundle.executableURL.URLByDeletingLastPathComponent.path;
    NSString *root = disk ? directory : SYSTEM_DIR;
    if (trial) root = [root stringByAppendingPathComponent:mode];
    NSString *path = [[root stringByAppendingPathComponent:BUNDLE] stringByAppendingPathComponent:PROGRAM];
    const char *file = path.fileSystemRepresentation;
    fprintf(stderr, "模式 %s，初始映像数 %u，路径在缓存中 %d\n",
            mode.UTF8String, countICL(), _dyld_shared_cache_contains_path(file));
    if (countICL() || _dyld_shared_cache_contains_path(file) == disk) return MISMATCH;
    if (disk && !matchesFile(path, mode)) return MISMATCH;
    if (native) return checkDefault(path, NO, work);


    if ([mode isEqual:@"preflight"]) {
        BOOL ok = dlopen_preflight(file);
        fprintf(stderr, "预检 %d\n", ok);
        return ok ? EXIT_SUCCESS : REFUSED;
    }
    if (!openDriver(mode, path)) return REFUSED;
    if (!verifyClass(objc_lookUpClass(PRINCIPAL), path, disk)) return WRONG_IMAGE;
#ifdef ICL_CONFIG_CHECK
    describeConfig(@"创建设备前", PRINCIPAL);
#endif
    return trial || [mode isEqual:@"device"] ? checkDefault(path, YES, work) : EXIT_SUCCESS;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc != 2 && argc != 3) return MISMATCH;
        alarm(TIMEOUT);
        char build[64] = {0};
        size_t size = sizeof(build);
        if (sysctlbyname("kern.osversion", build, &size, NULL, 0) || strcmp(build, BUILD)) return MISMATCH;
        NSString *mode = [NSString stringWithUTF8String:argv[1]];
        NSArray *modes = @[@"native", @"cache", @"preflight", @"disk", @"bundle", @"device", @"trial", @"dense"];
        if (![modes containsObject:mode]) return MISMATCH;
        NSString *work = argc == 3 ? [NSString stringWithUTF8String:argv[2]] : nil;
        if (work && (![@[@"native", @"device", @"trial", @"dense"] containsObject:mode] ||
                     ![@[@"pool", @"mask", @"math"] containsObject:work])) return MISMATCH;
        if (uuid_parse(UUID_TARGET, expectedUUID)) return MISMATCH;
        _dyld_register_func_for_add_image(added);
        _dyld_register_func_for_remove_image(removed);
        fprintf(stderr, "独立诊断 PID %d，任务 %s\n", getpid(), work.UTF8String ?: "仅检查加载");
        int code = runProbe(mode, work);
        fprintf(stderr, "退出码 %d\n", code);
        return code;
    }
}
