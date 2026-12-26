#import <MetalPerformanceShaders/MetalPerformanceShaders.h>
#import <math.h>

// 3×3、四通道，输入为 16×16 的有效卷积或 3×3 的全连接。
// 各项和所有部分和可由 FP16 精确表示，按结果逐项比对。
enum {
    SIDE = 16, KERNEL = 3, CHANNELS = 4, INPUTS = SIDE * SIDE * CHANNELS,
    TERMS = KERNEL * KERNEL * CHANNELS, WEIGHTS = TERMS * CHANNELS,
    SAMPLE_MOD = 11, WEIGHT_MOD = 7, SCALE = 16
};

static float sampleAt(int index) {
    int part = (index * 7 + index / CHANNELS * 3 + 1) % SAMPLE_MOD;
    return (float)(part - SAMPLE_MOD / 2) / SCALE;
}

static float weightAt(int index) {
    int part = (index * 5 + index / TERMS * 3 + 2) % WEIGHT_MOD;
    return (float)(part - WEIGHT_MOD / 2) / SCALE;
}

@interface SyntheticWeights : NSObject <MPSCNNConvolutionDataSource> {
    float _values[WEIGHTS];
}
@end

@implementation SyntheticWeights
- (instancetype)init {
    self = [super init];
    if (self) {
        for (int i = 0; i < WEIGHTS; i++) _values[i] = weightAt(i);
    }
    return self;
}
- (MPSCNNConvolutionDescriptor *)descriptor {
    return [MPSCNNConvolutionDescriptor cnnConvolutionDescriptorWithKernelWidth:KERNEL
        kernelHeight:KERNEL inputFeatureChannels:CHANNELS outputFeatureChannels:CHANNELS];
}
- (id)copyWithZone:(NSZone *)zone { (void)zone; return self; }
- (MPSDataType)dataType { return MPSDataTypeFloat32; }
- (void *)weights { return _values; }
- (float *)biasTerms { return NULL; }
- (NSString *)label { return @"合成权重"; }
- (BOOL)load { return YES; }
- (void)purge {}
@end

typedef union { float full[INPUTS]; _Float16 half[INPUTS]; } Grid;

static id<MTLTexture> makeTexture(id<MTLDevice> device, int side, BOOL half) {
    MTLPixelFormat format = half ? MTLPixelFormatRGBA16Float : MTLPixelFormatRGBA32Float;
    MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
        width:side height:side mipmapped:NO];
    desc.usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
    desc.storageMode = MTLStorageModeManaged;
    return [device newTextureWithDescriptor:desc];
}

static void fillInput(id<MTLTexture> texture, BOOL half) {
    Grid input;
    int side = (int)texture.width;
    for (int i = 0; i < side * side * CHANNELS; i++) {
        if (half) input.half[i] = (_Float16)sampleAt(i);
        else input.full[i] = sampleAt(i);
    }
    size_t row = side * CHANNELS * (half ? sizeof(_Float16) : sizeof(float));
    [texture replaceRegion:MTLRegionMake2D(0, 0, side, side) mipmapLevel:0 withBytes:&input bytesPerRow:row];
}

static float reference(int index, int outputSide) {
    int x = (index / CHANNELS) % outputSide, y = (index / CHANNELS) / outputSide;
    int width = outputSide + KERNEL - 1;
    float sum = 0;
    for (int i = 0; i < TERMS; i++) {
        int dx = (i / CHANNELS) % KERNEL, dy = (i / CHANNELS) / KERNEL;
        int source = ((y + dy) * width + x + dx) * CHANNELS + (i % CHANNELS);
        sum += sampleAt(source) * weightAt((index % CHANNELS) * TERMS + i);
    }
    return sum;
}

static BOOL compareOutput(id<MTLTexture> texture, BOOL half, BOOL dense) {
    Grid output;
    int side = (int)texture.width, count = side * side * CHANNELS;
    size_t row = side * CHANNELS * (half ? sizeof(_Float16) : sizeof(float));
    [texture getBytes:&output bytesPerRow:row fromRegion:MTLRegionMake2D(0, 0, side, side) mipmapLevel:0];
    float maxError = 0;
    unsigned nonzero = 0;
    for (int i = 0; i < count; i++) {
        float value = half ? (float)output.half[i] : output.full[i];
        if (!isfinite(value)) return NO;
        nonzero += value != 0;
        maxError = fmaxf(maxError, fabsf(value - reference(i, side)));
    }
    fprintf(stderr, "%s %s，%d 个值，非零 %u，最大绝对误差 %.6g\n",
            half ? "FP16" : "FP32", dense ? "全连接" : "卷积", count, nonzero, maxError);
    return maxError == 0 && nonzero > 0;
}

static BOOL evaluateCase(id<MTLDevice> device, BOOL half, BOOL dense) {
    int side = dense ? KERNEL : SIDE;
    id<MTLTexture> input = makeTexture(device, side, half);
    id<MTLTexture> output = makeTexture(device, side - KERNEL + 1, half);
    if (!input || !output) return NO;
    fillInput(input, half);
    Class type = dense ? MPSCNNFullyConnected.class : MPSCNNConvolution.class;
    SyntheticWeights *weights = [SyntheticWeights new];
    MPSCNNConvolution *op = [[type alloc] initWithDevice:device weights:weights];
    if (!op) return NO;
    op.offset = (MPSOffset){KERNEL / 2, KERNEL / 2, 0};
    MPSImage *source = [[MPSImage alloc] initWithTexture:input featureChannels:CHANNELS];
    MPSImage *target = [[MPSImage alloc] initWithTexture:output featureChannels:CHANNELS];
    id<MTLCommandQueue> queue = [device newCommandQueue];
    id<MTLCommandBuffer> buffer = [queue commandBuffer];
    [op encodeToCommandBuffer:buffer sourceImage:source destinationImage:target];
    id<MTLBlitCommandEncoder> blit = [buffer blitCommandEncoder];
    [blit synchronizeResource:output];
    [blit endEncoding];
    [buffer commit];
    [buffer waitUntilCompleted];
    return buffer.status == MTLCommandBufferStatusCompleted && compareOutput(output, half, dense);
}

int checkDriverMath(id<MTLDevice> device) {
    BOOL ok = evaluateCase(device, NO, NO);
    ok &= evaluateCase(device, YES, NO);
    ok &= evaluateCase(device, NO, YES);
    ok &= evaluateCase(device, YES, YES);
    return ok ? EXIT_SUCCESS : EXIT_FAILURE;
}
