#import "ICLPooling.h"
#import <CommonCrypto/CommonDigest.h>

typedef struct {
    NSUInteger length;
    const char *digest;
    const char *kernel;
} Shader;

// 仅保留在本机预热或独立池化数值试验中实际遇到的九段。
static const Shader SHADERS[] = {
    {8562, "cc544def75847c89ce62f065d06264aa48a43939bcc941ac7fb1df8ee624e331", "conv_naive"},
    {5901, "a3e7163d003ff7901fd1dfce521f766e3839a70ed3aef399bda6a41b977065a0", "conv_fp32_opt"},
    {7553, "3e89aa131dde06bd2f69bd5fb7e7cdef2c47297ce91125d5b0898c578106219e", "conv_fp32_b2_opt"},
    {7007, "b230563a54d33173461642c46fad5f48c6f8e689e78af9b5bc622f2197980df1", "conv_accumulator"},
    {7638, "85fa333884d846f285f0470bd32507945030adfa06a0cd16ac912a2172b4d4d1", "conv_fp16_opt"},
    {14914, "1231591a7366acb881beac024216b25730a309ab5a56cdc6334a90361c84e584", "conv_optimized"},
    {6173, "67f1e9a57682e86c78cf9f8e4b05e89a18bb40b92255555dc9735c2f06346141", "intel_fully_connected"},
    {3864, "88f6659a00e56e8da8c3a09323ffa5e5959134132547997fbb7c63ca18d8566b", "intel_naive_pooling_generic"},
    {6925, "286ce78b37a7c1de792ca1ddd9262f4b606b372dff614690ae74d0abbe64c2a7", "intel_outblock_pooling_generic"},
};
static const size_t SHADER_COUNT = sizeof(SHADERS) / sizeof(SHADERS[0]);

static BOOL hasDigest(NSString *source, const char *expected) {
    NSData *utf8 = [source dataUsingEncoding:NSUTF8StringEncoding];
    if (!utf8 || utf8.length != source.length) return NO;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(utf8.bytes, (CC_LONG)utf8.length, digest);
    char hex[CC_SHA256_DIGEST_LENGTH * 2 + 1];
    for (size_t i = 0; i < sizeof(digest); i++)
        snprintf(hex + 2 * i, 3, "%02x", digest[i]);
    return strcmp(hex, expected) == 0;
}

// 同一份转换声明也用于卷积和全连接，逐段核对完整内容。
const char *ICLShaderName(NSString *source) {
    for (size_t i = 0; i < SHADER_COUNT; i++) {
        if (source.length == SHADERS[i].length && hasDigest(source, SHADERS[i].digest))
            return SHADERS[i].kernel;
    }
    return NULL;
}

NSString *ICLShaderSource(id<MTLDevice> device, NSString *source, MTLLanguageVersion language) {
    if (language != MTLLanguageVersion2_1 || !ICLShaderName(source) || !ICLDriverMatches(device)) return source;
    NSString *header = @"uint4 air_convert__uint4(ushort4 val) __asm(\"air.convert.u.v4i32.u.v4i16\");\n"
                       @"ushort4 air_convert__ushort4(uint4 val) __asm(\"air.convert.u.v4i16.u.v4i32\");\n"
                       @"float4 air_convert__float4(half4 val) __asm(\"air.convert.f.v4f32.f.v4f16\");\n"
                       @"half4 air_convert__half4(float4 val) __asm(\"air.convert.f.v4f16.f.v4f32\");";
    if (![source containsString:header]) return source;
    NSString *constructors = @"#define air_convert__uint4 uint4\n#define air_convert__ushort4 ushort4\n"
                              @"#define air_convert__float4 float4\n#define air_convert__half4 half4";
    return [source stringByReplacingOccurrencesOfString:header withString:constructors];
}
