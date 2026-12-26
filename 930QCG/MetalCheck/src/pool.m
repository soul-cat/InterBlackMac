#import "observer.h"
#import <MetalPerformanceShaders/MetalPerformanceShaders.h>
#import <math.h>

enum { INPUT_SIDE = 4, STRIDE = 2, OUTPUT_SIDE = INPUT_SIDE / STRIDE, CHANNELS = 4,
       INPUT_COUNT = INPUT_SIDE * INPUT_SIDE * CHANNELS,
       OUTPUT_COUNT = OUTPUT_SIDE * OUTPUT_SIDE * CHANNELS, FRACTION_SCALE = 8 };

static id<MTLTexture> texture(id<MTLDevice> device, NSUInteger side, MTLPixelFormat format) {
    MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
        width:side height:side mipmapped:NO];
    desc.usage = MTLTextureUsageShaderRead | MTLTextureUsageShaderWrite;
    desc.storageMode = MTLStorageModeManaged;
    return [device newTextureWithDescriptor:desc];
}

static float sampleValue(int x, int y, int channel) {
    return (float)((x * 7 + y * 13 + channel * 3) % 31 - 15) / FRACTION_SCALE;
}

static float expected(int index, BOOL useMax) {
    int x = index / CHANNELS % OUTPUT_SIDE * STRIDE;
    int y = index / CHANNELS / OUTPUT_SIDE * STRIDE;
    float combined = useMax ? -INFINITY : 0;
    for (int j = 0; j < STRIDE * STRIDE; j++) {
        float value = sampleValue(x + j % STRIDE, y + j / STRIDE, index % CHANNELS);
        combined = useMax ? fmaxf(combined, value) : combined + value;
    }
    return useMax ? combined : combined / (STRIDE * STRIDE);
}

static BOOL verify(id<MTLTexture> output, BOOL useMax) {
    union { float full[OUTPUT_COUNT]; _Float16 half[OUTPUT_COUNT]; } values;
    BOOL isHalf = output.pixelFormat == MTLPixelFormatRGBA16Float;
    NSUInteger rowBytes = OUTPUT_SIDE * CHANNELS * (isHalf ? sizeof(_Float16) : sizeof(float));
    [output getBytes:&values bytesPerRow:rowBytes
          fromRegion:MTLRegionMake2D(0, 0, OUTPUT_SIDE, OUTPUT_SIDE) mipmapLevel:0];
    float maxError = 0;
    for (int i = 0; i < OUTPUT_COUNT; i++) {
        float value = isHalf ? (float)values.half[i] : values.full[i];
        if (!isfinite(value)) return NO;
        maxError = fmaxf(maxError, fabsf(value - expected(i, useMax)));
    }
    fprintf(stderr, "试验 %s %s池化，%d 个值，最大绝对误差 %.6g\n",
            isHalf ? "FP16" : "FP32", useMax ? "最大" : "平均", OUTPUT_COUNT, maxError);
    return maxError == 0;
}

static BOOL evaluate(id<MTLDevice> device, id<MTLTexture> input, BOOL useMax) {
    Class type = useMax ? MPSCNNPoolingMax.class : MPSCNNPoolingAverage.class;
    MPSCNNPooling *pool = [[type alloc] initWithDevice:device kernelWidth:STRIDE kernelHeight:STRIDE
                                      strideInPixelsX:STRIDE strideInPixelsY:STRIDE];
    if (!pool) return NO;
    pool.offset = (MPSOffset){STRIDE / 2, STRIDE / 2, 0};
    id<MTLTexture> output = texture(device, OUTPUT_SIDE, input.pixelFormat);
    if (!output) return NO;
    MPSImage *inImage = [[MPSImage alloc] initWithTexture:input featureChannels:CHANNELS];
    MPSImage *outImage = [[MPSImage alloc] initWithTexture:output featureChannels:CHANNELS];
    id<MTLCommandQueue> queue = [device newCommandQueue];
    id<MTLCommandBuffer> buffer = [queue commandBuffer];
    [pool encodeToCommandBuffer:buffer sourceImage:inImage destinationImage:outImage];
    id<MTLBlitCommandEncoder> blit = [buffer blitCommandEncoder];
    [blit synchronizeResource:output];
    [blit endEncoding];
    [buffer commit];
    [buffer waitUntilCompleted];
    return buffer.status == MTLCommandBufferStatusCompleted && verify(output, useMax);
}

static BOOL checkFormat(id<MTLDevice> device, MTLPixelFormat format) {
    union { float full[INPUT_COUNT]; _Float16 half[INPUT_COUNT]; } grid;
    BOOL isHalf = format == MTLPixelFormatRGBA16Float;
    for (int i = 0; i < INPUT_COUNT; i++) {
        float value = sampleValue(i / CHANNELS % INPUT_SIDE, i / CHANNELS / INPUT_SIDE, i % CHANNELS);
        if (isHalf) grid.half[i] = (_Float16)value;
        else grid.full[i] = value;
    }
    id<MTLTexture> input = texture(device, INPUT_SIDE, format);
    if (!input) return NO;
    NSUInteger rowBytes = INPUT_SIDE * CHANNELS * (isHalf ? sizeof(_Float16) : sizeof(float));
    [input replaceRegion:MTLRegionMake2D(0, 0, INPUT_SIDE, INPUT_SIDE)
             mipmapLevel:0 withBytes:&grid bytesPerRow:rowBytes];
    BOOL average = evaluate(device, input, NO);
    BOOL maximum = evaluate(device, input, YES);
    return average && maximum;
}

int checkPooling(id<MTLDevice> device) {
    BOOL full = checkFormat(device, MTLPixelFormatRGBA32Float);
    BOOL half = checkFormat(device, MTLPixelFormatRGBA16Float);
    return full && half ? EXIT_SUCCESS : EXIT_FAILURE;
}
