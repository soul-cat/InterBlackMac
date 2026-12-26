#import <Metal/Metal.h>
#import <math.h>
#import <stdint.h>

// 每组输入的低 16 位覆盖全部位模式。每个半精度舍入中点测左邻、本身、右邻。
enum { LANES = 4, PATTERNS = UINT16_MAX + 1, NEIGHBORS = 3, COUNT = PATTERNS * NEIGHBORS };
enum { SIGN = 0x8000, MAX_FINITE = 0x7bff, DECISION = 65520 };
typedef struct {
    uint32_t wide[LANES];
    float real[LANES];
    uint16_t small[LANES];
    uint16_t bits[LANES];
} Vectors;

static NSString *const COMPUTE =
    @"struct V { uint4 wide; float4 real; ushort4 small; ushort4 bits; };\n"
    @"kernel void probe(device const V* src [[buffer(0)]], device V* dst [[buffer(1)]],"
    @" uint i [[thread_position_in_grid]]) {\n"
    @"  dst[i].wide = air_convert__uint4(src[i].small);\n"
    @"  dst[i].small = air_convert__ushort4(src[i].wide);\n"
    @"  dst[i].real = air_convert__float4(as_type<half4>(src[i].bits));\n"
    @"  dst[i].bits = as_type<ushort4>(air_convert__half4(src[i].real));\n"
    @"}\n";

static float expandHalf(uint16_t bits) {
    _Float16 half;
    memcpy(&half, &bits, sizeof(half));
    return (float)half;
}

static float sampleFloat(uint16_t bits, unsigned side) {
    unsigned magnitude = bits & ~SIGN;
    if (magnitude > MAX_FINITE) return expandHalf(bits);
    float center = magnitude == MAX_FINITE ? DECISION :
        (expandHalf(magnitude) + expandHalf(magnitude + 1)) * 0.5f;
    if (bits & SIGN) center = -center;
    if (side == 1) return center;
    return nextafterf(center, side ? INFINITY : -INFINITY);
}

static void prepare(Vectors *inputs) {
    for (unsigned i = 0; i < COUNT; i++) {
        Vectors *v = inputs + i / LANES;
        unsigned lane = i % LANES, side = i / PATTERNS;
        uint16_t pattern = (uint16_t)i;
        v->bits[lane] = v->small[lane] = pattern;
        v->wide[lane] = (side == NEIGHBORS - 1 ? 0xffff0000u : side * PATTERNS) | pattern;
        v->real[lane] = sampleFloat(pattern, side);
    }
}

static BOOL sameValue(float actual, float expected) {
    if (isnan(expected)) return isnan(actual);
    return memcmp(&actual, &expected, sizeof(float)) == 0;
}

static BOOL verify(const Vectors *inputs, const Vectors *outputs) {
    unsigned widen = 0, narrow = 0, expand = 0, round = 0;
    for (unsigned i = 0; i < COUNT; i++) {
        const Vectors *src = inputs + i / LANES, *dst = outputs + i / LANES;
        unsigned j = i % LANES;
        widen += dst->wide[j] != src->small[j];
        narrow += dst->small[j] != (uint16_t)src->wide[j];
        expand += !sameValue(dst->real[j], expandHalf(src->bits[j]));
        round += !sameValue(expandHalf(dst->bits[j]), (float)(_Float16)src->real[j]);
    }
    fprintf(stderr, "每类 %u 个标量，差异数依次为整数扩展 %u、收窄 %u、"
            "半转单 %u、单转半 %u\n", COUNT, widen, narrow, expand, round);
    return !(widen + narrow + expand + round);
}

static BOOL execute(id<MTLDevice> device, id<MTLComputePipelineState> pipeline) {
    NSUInteger size = COUNT / LANES * sizeof(Vectors);
    id<MTLBuffer> src = [device newBufferWithLength:size options:MTLResourceStorageModeShared];
    id<MTLBuffer> dst = [device newBufferWithLength:size options:MTLResourceStorageModeShared];
    if (!src || !dst) return NO;
    prepare(src.contents);
    id<MTLCommandQueue> queue = [device newCommandQueue];
    id<MTLCommandBuffer> command = [queue commandBuffer];
    id<MTLComputeCommandEncoder> encoder = [command computeCommandEncoder];
    if (!encoder) return NO;
    [encoder setComputePipelineState:pipeline];
    [encoder setBuffer:src offset:0 atIndex:0];
    [encoder setBuffer:dst offset:0 atIndex:1];
    NSUInteger width = pipeline.threadExecutionWidth;
    [encoder dispatchThreads:MTLSizeMake(COUNT / LANES, 1, 1)
       threadsPerThreadgroup:MTLSizeMake(width, 1, 1)];
    [encoder endEncoding];
    [command commit];
    [command waitUntilCompleted];
    return command.status == MTLCommandBufferStatusCompleted && verify(src.contents, dst.contents);
}

static MTLCompileOptions *compileOptions(void) {
    MTLCompileOptions *options = [MTLCompileOptions new];
    options.languageVersion = MTLLanguageVersion2_1;
    if (@available(macOS 15.0, *)) options.mathMode = MTLMathModeSafe;
    return options;
}

static id<MTLLibrary> compile(id<MTLDevice> device, NSString *header, NSError **error) {
    NSString *source = [NSString stringWithFormat:
        @"#include <metal_stdlib>\nusing namespace metal;\n%@\n%@", header, COMPUTE];
    return [device newLibraryWithSource:source options:compileOptions() error:error];
}

static NSUInteger asmErrors(NSError *error) {
    if (![error.domain isEqualToString:MTLLibraryErrorDomain] ||
        error.code != MTLLibraryErrorCompileFailure) return 0;
    NSString *diagnosis = @"illegal string literal in 'asm'";
    NSUInteger found = [error.localizedDescription componentsSeparatedByString:diagnosis].count;
    return found ? found - 1 : 0;
}

static BOOL expectAsmError(id<MTLDevice> device, NSString *name, NSString *header) {
    NSError *error = nil;
    id<MTLLibrary> library = compile(device, header, &error);
    NSUInteger found = asmErrors(error);
    NSUInteger expected = [header componentsSeparatedByString:@"__asm("].count - 1;
    fprintf(stderr, "%s，预期 %lu 条 asm 错误，检出 %lu 条\n",
            name.UTF8String, expected, found);
    return !library && expected && found == expected;
}

// 梯度只编译合成配置，不分配纹理，不调度计算。
static NSArray<NSString *> *gradientFlags(NSString *source) {
    NSArray *flags = @[@"BFLOAT_SRCGRAD", @"BFLOAT_DSTGRAD", @"BFLOAT_SRCTEX",
                       @"HALF_FLOAT_WEIGHTS", @"CLAMP_TO_ZERO"];
    NSMutableArray *used = [NSMutableArray array];
    for (NSString *flag in flags) {
        if ([source containsString:[@"#if " stringByAppendingString:flag]]) [used addObject:flag];
    }
    return used;
}

static MTLCompileOptions *gradientOptions(NSArray *flags, NSUInteger bits) {
    MTLCompileOptions *options = compileOptions();
    NSMutableDictionary *macros = [@{@"KERNEL_WIDTH": @3, @"KERNEL_HEIGHT": @3,
        @"STRIDE_X": @1, @"STRIDE_Y": @1, @"DILATION_RATE_X": @1, @"DILATION_RATE_Y": @1}
        mutableCopy];
    for (NSUInteger i = 0; i < flags.count; i++) macros[flags[i]] = @((bits >> i) & 1);
    options.preprocessorMacros = macros;
    return options;
}

static BOOL matchesOtherError(NSString *name, NSError *error, NSDictionary *macros) {
    NSString *message = error.localizedDescription;
    if (asmErrors(error)) return NO;
    if ([name isEqual:@"conv_gradient_opt"] && [macros[@"HALF_FLOAT_WEIGHTS"] boolValue])
        return [message containsString:@"assigning to 'half' from incompatible type 'device half4'"];
    if (![name isEqual:@"conv_gradient_weights_opt"]) return NO;
    BOOL grad = [macros[@"BFLOAT_SRCGRAD"] boolValue], src = [macros[@"BFLOAT_SRCTEX"] boolValue];
    return (grad || src) && grad == [message containsString:@"undeclared identifier 'grad'"] &&
        src == [message containsString:@"undeclared identifier 'src'"];
}

static NSString *gradientSource(NSString *source, NSDictionary *changes) {
    if (!source) return nil;
    NSString *full = [@"#include <metal_stdlib>\n" stringByAppendingString:source];
    if (!changes) return full;
    return [full stringByReplacingOccurrencesOfString:changes[@"old"] withString:changes[@"new"]];
}

static BOOL checkGradient(id<MTLDevice> device, NSDictionary *cases, NSString *name) {
    NSString *original = gradientSource(cases[@"gradients"][name], nil);
    NSString *fixed = gradientSource(cases[@"gradients"][name], cases);
    NSString *trial = gradientSource(cases[@"hypotheses"][name], cases);
    NSArray *flags = gradientFlags(original);
    NSUInteger count = 1u << flags.count, rejected = 0, compiled = 0, additional = 0;
    NSUInteger declarations = [cases[@"old"] componentsSeparatedByString:@"\n"].count;
    for (NSUInteger bits = 0; bits < count; bits++) {
        MTLCompileOptions *options = gradientOptions(flags, bits);
        NSError *error = nil;
        id<MTLLibrary> before = [device newLibraryWithSource:original options:options error:&error];
        rejected += !before && asmErrors(error) == declarations;
        NSError *failure = nil;
        id<MTLLibrary> after = [device newLibraryWithSource:fixed options:options error:&failure];
        compiled += [after.functionNames containsObject:name];
        if (after || !trial || !matchesOtherError(name, failure, options.preprocessorMacros)) continue;
        id<MTLLibrary> test = [device newLibraryWithSource:trial options:options error:NULL];
        additional += [test.functionNames containsObject:name];
    }
    fprintf(stderr, "%s，组合 %lu，原声明报错 %lu，四行修正通过 %lu，另行试改通过 %lu\n",
            name.UTF8String, count, rejected, compiled, additional);
    return rejected == count && compiled + additional == count;
}

static BOOL checkCases(id<MTLDevice> device, NSDictionary *cases) {
    NSString *fixed = cases[@"new"];
    NSDictionary *extras = cases[@"extra"];
    if (!fixed.length || ![cases[@"old"] length] || !extras.count) return NO;
    BOOL matched = expectAsmError(device, @"旧四行", cases[@"old"]);
    for (NSString *name in extras) {
        NSString *header = [NSString stringWithFormat:@"%@\n%@", fixed, extras[name]];
        matched &= expectAsmError(device, name, header);
    }
    for (NSString *name in cases[@"gradients"]) matched &= checkGradient(device, cases, name);
    NSError *error = nil;
    id<MTLLibrary> library = compile(device, fixed, &error);
    id<MTLFunction> function = [library newFunctionWithName:@"probe"];
    if (!function) return NO;
    id<MTLComputePipelineState> pipeline = [device newComputePipelineStateWithFunction:function
                                                                                 error:&error];
    if (!pipeline) return NO;
    return execute(device, pipeline) && matched;
}

int main(void) {
    @autoreleasepool {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) return EXIT_FAILURE;
        fprintf(stderr, "合成转换探针，设备 %s，MSL 2.1\n", device.name.UTF8String);
        NSData *input = NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
        NSDictionary *cases = [NSJSONSerialization JSONObjectWithData:input options:0 error:NULL];
        return checkCases(device, cases) ? EXIT_SUCCESS : EXIT_FAILURE;
    }
}
