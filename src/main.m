#import "observer.h"
#import <CoreML/CoreML.h>
#import <CoreVideo/CoreVideo.h>
#import <Vision/Vision.h>
#import <dlfcn.h>
#import <unistd.h>

@protocol ImageModelProvider
+ (id)sharedResource;
- (id)safetyHandlerTypeN;
@end

static const size_t SIDE = 320;
static const int TEST_TIMEOUT = 115;
enum { POOL_REQUESTS = 6, MODEL_REQUESTS = 385, MASK_REQUESTS = 695 };
static NSString *const KERNEL = @"#include <metal_stdlib>\nusing namespace metal;\n"
    @"kernel void check_value(device uint *x [[buffer(0)]], uint t [[thread_position_in_grid]])"
    @"{ x[t] = x[t] + 1; }";

static int checkMetal(id<MTLDevice> device) {
    NSError *error = nil;
    id<MTLLibrary> library = [device newLibraryWithSource:KERNEL options:nil error:&error];
    if (!library) return EXIT_FAILURE;
    id<MTLFunction> kernel = [library newFunctionWithName:@"check_value"];
    id<MTLComputePipelineState> pipeline = [device newComputePipelineStateWithFunction:kernel error:&error];
    if (!pipeline) return EXIT_FAILURE;
    id<MTLBuffer> value = [device newBufferWithLength:sizeof(uint32_t) options:MTLResourceStorageModeShared];
    if (!value) return EXIT_FAILURE;
    *(uint32_t *)value.contents = 0;
    id<MTLCommandQueue> queue = [device newCommandQueue];
    id<MTLCommandBuffer> command = [queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
    [encoder setComputePipelineState:pipeline];
    [encoder setBuffer:value offset:0 atIndex:0];
    [encoder dispatchThreadgroups:MTLSizeMake(1,1,1) threadsPerThreadgroup:MTLSizeMake(1,1,1)];
    [encoder endEncoding];
    [command commit];
    [command waitUntilCompleted];
    return command.status == MTLCommandBufferStatusCompleted && *(uint32_t *)value.contents == 1
        ? EXIT_SUCCESS : EXIT_FAILURE;
}

// 只在本进程构造图像分类模型，不打开媒体库，也不接收任何外部图像。
static int checkModel(void) {
    const char *path = "/System/Library/PrivateFrameworks/MediaAnalysis.framework/MediaAnalysis";
    if (!dlopen(path, RTLD_LOCAL | RTLD_LAZY)) return EXIT_FAILURE;
    Class type = NSClassFromString(@"MADImageSafetyClassificationResource");
    if (![type respondsToSelector:@selector(sharedResource)]) return EXIT_FAILURE;
    id resource = [(Class<ImageModelProvider>)type sharedResource];
    if (![resource respondsToSelector:@selector(safetyHandlerTypeN)]) return EXIT_FAILURE;
    id handler = [(id<ImageModelProvider>)resource safetyHandlerTypeN];
    if (!handler) return EXIT_FAILURE;
    fprintf(stderr, "试验 图像分类模型初始化 %s\n", NSStringFromClass([handler class]).UTF8String);
    return EXIT_SUCCESS;
}

static CVPixelBufferRef createFrame(void) {
    NSDictionary *properties = @{(__bridge NSString *)kCVPixelBufferIOSurfacePropertiesKey:@{}};
    CVPixelBufferRef frame = NULL;
    CVReturn status = CVPixelBufferCreate(NULL, SIDE, SIDE, kCVPixelFormatType_32BGRA,
                                         (__bridge CFDictionaryRef)properties, &frame);
    if (status != kCVReturnSuccess) return NULL;
    if (CVPixelBufferLockBaseAddress(frame, 0) != kCVReturnSuccess) {
        CVPixelBufferRelease(frame);
        return NULL;
    }
    memset(CVPixelBufferGetBaseAddress(frame), 0, CVPixelBufferGetBytesPerRow(frame) * SIDE);
    CVPixelBufferUnlockBaseAddress(frame, 0);
    return frame;
}

static BOOL selectCPU(VNRequest *request) {
    NSError *error = nil;
    NSDictionary *choices = [request supportedComputeStageDevicesAndReturnError:&error];
    if (!choices.count) {
        fprintf(stderr, "诊断 计算阶段不可用 %s\n", (error.localizedDescription ?: @"").UTF8String);
        return NO;
    }
    for (VNComputeStage stage in choices) {
        fprintf(stderr, "诊断 %s 可选设备 %s\n", stage.UTF8String, [choices[stage] description].UTF8String);
        id device = nil;
        for (id candidate in choices[stage]) {
            if ([candidate isKindOfClass:MLCPUComputeDevice.class]) device = candidate;
        }
        if (![device isKindOfClass:MLCPUComputeDevice.class]) return NO;
        [request setComputeDevice:device forComputeStage:stage];
        fprintf(stderr, "CPU 阶段 %s\n", stage.UTF8String);
    }
    return YES;
}

static int checkVision(NSString *mode, BOOL useCPU) {
    VNRequest *request = nil;
    if ([mode isEqual:@"mask"]) request = [VNGenerateForegroundInstanceMaskRequest new];
    if ([mode isEqual:@"gating"]) request = [NSClassFromString(@"VNGenerateInstanceMaskGatingRequest") new];
    if ([mode isEqual:@"person"]) request = [VNGeneratePersonSegmentationRequest new];
    if (!request) return EXIT_FAILURE;
    if (useCPU && !selectCPU(request)) return EXIT_FAILURE;
    CVPixelBufferRef frame = createFrame();
    if (!frame) return EXIT_FAILURE;
    VNImageRequestHandler *handler = [[VNImageRequestHandler alloc] initWithCVPixelBuffer:frame options:@{}];
    NSError *error = nil;
    BOOL ok = [handler performRequests:@[request] error:&error];
    CVPixelBufferRelease(frame);
    fprintf(stderr, "Vision 请求成功=%d 结果数=%lu\n", ok, (unsigned long)request.results.count);
    if (error) fprintf(stderr, "%.360s\n", error.localizedDescription.UTF8String);
    return ok ? EXIT_SUCCESS : EXIT_FAILURE;
}

static int runMode(NSString *mode, NSArray *arguments, id<MTLDevice> device) {
    if ([mode isEqual:@"basic"]) return checkMetal(device);
    if ([mode isEqual:@"pool"]) return checkPooling(device);
    if ([mode isEqual:@"model"]) return checkModel();
    if ([mode isEqual:@"preheat"]) {
        if (checkModel() != EXIT_SUCCESS) return EXIT_FAILURE;
        if (![arguments containsObject:@"plain"]) printSummary();
        if ([arguments containsObject:@"verify"] && !verifiedCounts(MODEL_REQUESTS))
            return EXIT_FAILURE;
        return checkVision(@"mask", NO);
    }
    return checkVision(mode, [arguments containsObject:@"cpu"]);
}

static BOOL checkTotals(NSString *mode) {
    if ([mode isEqual:@"pool"]) return verifiedCounts(POOL_REQUESTS);
    if ([mode isEqual:@"mask"]) return verifiedCounts(MASK_REQUESTS);
    if ([mode isEqual:@"model"]) return verifiedCounts(MODEL_REQUESTS);
    if ([mode isEqual:@"preheat"]) return verifiedCounts(MODEL_REQUESTS + MASK_REQUESTS);
    return NO;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        if (argc < 2) return EXIT_FAILURE;
        alarm(TEST_TIMEOUT);
        NSArray *arguments = NSProcessInfo.processInfo.arguments;
        BOOL verify = [arguments containsObject:@"verify"];
        if (verify && (![arguments containsObject:@"adapt"] || [arguments containsObject:@"plain"]))
            return EXIT_FAILURE;
        NSString *mode = [NSString stringWithUTF8String:argv[1]];
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) return EXIT_FAILURE;
        fprintf(stderr, "进程 %d，设备 %s，模式 %s\n", getpid(), device.name.UTF8String, argv[1]);
        if (![arguments containsObject:@"plain"])
            observeDevice(device, [arguments containsObject:@"brief"], [arguments containsObject:@"adapt"]);
        int status = runMode(mode, arguments, device);
        if (![arguments containsObject:@"plain"]) printSummary();
        if (verify && !checkTotals(mode)) {
            fputs("未满足本机编译与适配计数，不通过\n", stderr);
            status = EXIT_FAILURE;
        }
        fprintf(stderr, "退出码 %d\n", status);
        return status;
    }
}
