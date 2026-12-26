#include "ICLPort.h"
#include <CommonCrypto/CommonDigest.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    size_t length;
    bool media;
    const char *name;
    const char *before;
    const char *after;
} Template;

// 由 25G450 的 ICL 源码及按上游规则计算的预期输出生成。仅包含指纹。
static const Template TEMPLATES[] = {
    {8562, true, "conv_naive",
     "cc544def75847c89ce62f065d06264aa48a43939bcc941ac7fb1df8ee624e331",
     "b0498cb11aa5409bd9565968ed687c4ea3059215ac3058ef58aecee1cfe612b0"},
    {5901, true, "conv_fp32_opt",
     "a3e7163d003ff7901fd1dfce521f766e3839a70ed3aef399bda6a41b977065a0",
     "43837115a249c45ca2bc3df9ad098b74ec873ab0ac72f126380c9c57eb7411dd"},
    {7553, true, "conv_fp32_b2_opt",
     "3e89aa131dde06bd2f69bd5fb7e7cdef2c47297ce91125d5b0898c578106219e",
     "d9292acedf50bdd494ccc1d3dac0459e1db2aa7d3c8901c755ea76275044221d"},
    {4184, false, "conv_fp32_opt_1x1_mbr4",
     "a0dc520ec9b7d3502ac38dba8d825ebbd13bd482423abdc4a28090c48d29e459",
     "0ffe63772e0187019c2146b66de9f1871b9853573f1f4b56c9ad8dd1b6b908c1"},
    {4966, false, "conv_fp32_opt_1x1_mbr8",
     "ed33cc33deeef4b55057a4cf2c0c1c0f327bafc2e84d0915a7fd317fa54a5660",
     "32df3c85d76e7e854bc08cbbd4a817b862027d1218523cb2ae0a81ea1f74d85d"},
    {5870, false, "conv_fp32_opt_1x1_mbr16",
     "00c323ce7789c267eead1ab9a37dce8fe05374a33a5e09c540ce32c6401bbdca",
     "ee594ce5ecd24c1cd977facd70a5b62a527509779d5ff5c864a0a2abb5887407"},
    {7007, true, "conv_accumulator",
     "b230563a54d33173461642c46fad5f48c6f8e689e78af9b5bc622f2197980df1",
     "0cfb6cff689d0745f4411471dee0a5a72c8eff62927b14903246acf992dc27f0"},
    {7638, true, "conv_fp16_opt",
     "85fa333884d846f285f0470bd32507945030adfa06a0cd16ac912a2172b4d4d1",
     "32f59170f759a8185d35a48a88f0fd283c101008c8743211db93649288b62c38"},
    {14914, true, "conv_optimized",
     "1231591a7366acb881beac024216b25730a309ab5a56cdc6334a90361c84e584",
     "120e212e2ea80883c975939f0c96794c7a70a79921054672d8a21d9c57b64c77"},
    {6173, true, "intel_fully_connected",
     "67f1e9a57682e86c78cf9f8e4b05e89a18bb40b92255555dc9735c2f06346141",
     "f30472bf5caebeb13d1899f63639c3353d2a1bf5ba93b2d6c24b3a2aef5a7543"},
    {6175, false, "intel_fully_connected_weights_tex_media_block_read_tex",
     "3f7d06080aae11ab035ff0df3583658388ad24804d8958cb9b31cb75431615d0",
     "4633662dc5a474b68f0f76a05c9698ee2173631a67d33792fd6161c01fc69186"},
    {3864, true, "intel_naive_pooling_generic",
     "88f6659a00e56e8da8c3a09323ffa5e5959134132547997fbb7c63ca18d8566b",
     "cdcfd9f90d55e4b89809f7ae6775bc7e8c2b9ba7f178725037dc78291fbb3ab9"},
    {6925, true, "intel_outblock_pooling_generic",
     "286ce78b37a7c1de792ca1ddd9262f4b606b372dff614690ae74d0abbe64c2a7",
     "796768c3d2ae08d1d9ba005ad550d2846ab5901a5de6b254cd858e7090688146"},
    {3680, false, "naive_conv_gradient",
     "525d3eced493a1bfae9bcc12bb42b8c75d68e53756030f294091c049d1cd38c5",
     "ed5708c3e4131cd0e87e4d6d52ff7fec2d7e98640f0c9a6870ee141b7a5ba668"},
    {3924, false, "naive_conv_gradient_weights",
     "633c2b2aed19cd82528c118f1bc662ab5da8542c707dd1cf3f94f6aead9cc889",
     "160c7f3fe1fca736483a60a9ffabf07563e95367f56e7955b2678fcbc94186f3"},
    {5947, false, "conv_gradient_opt",
     "b750facb1ac5a29a660f28dad517b90a8c08d184d570ea1dd3563afe9092b8f9",
     "1dffad4a12589c4c99b47b049be32b1bbeb1d657e4a484b1506e1dc704eb04d0"},
    {8836, false, "conv_gradient_opt_spatial",
     "4f328df8ab8534576ec889344bba27aa6f199ea726638ca7af04127ec8944d81",
     "96f55f2ee03fd659d5c4d0fa7de89ba0e8c7df269343ec5c478c753133d76cf1"},
    {4787, false, "conv_gradient_weights_opt",
     "cef50c1b589ba584d8c5480c82ef290a77712d3979d463ab28de42cbfb133860",
     "5dd2240b36e55da0adbaa9eb49b25dc1ceb549f6a399672bfe5d8b56e343a73c"},
};

static const char *const CONSTRUCTORS[] = {
    "#define air_convert__uint4 uint4",
    "#define air_convert__ushort4 ushort4",
    "#define air_convert__float4 float4",
    "#define air_convert__half4 half4",
};
static const char PREAMBLE[] = "\nusing namespace metal;\n\n";
static const char HEX[] = "0123456789abcdef";

static bool matches(const char *source, size_t length, const char *expected) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(source, (CC_LONG)length, digest);
    for (size_t i = 0; i < sizeof(digest); i++) {
        if (expected[i * 2] != HEX[digest[i] >> 4] ||
            expected[i * 2 + 1] != HEX[digest[i] & 15]) return false;
    }
    return true;
}

static const Template *identify(const char *source, size_t length, ICLPortScope scope) {
    if (!source || (scope != ICLPortMedia && scope != ICLPortAllSources)) return NULL;
    for (size_t i = 0; i < sizeof(TEMPLATES) / sizeof(*TEMPLATES); i++) {
        const Template *entry = &TEMPLATES[i];
        if (length != entry->length || (scope == ICLPortMedia && !entry->media)) continue;
        if (matches(source, length, entry->before)) return entry;
    }
    return NULL;
}

// 只在调用方的一段已核实的着色器副本内按行留白，行号和正文位置不变。
static bool convertLines(char *text, size_t length) {
    if (length < sizeof(PREAMBLE) || memcmp(text, PREAMBLE, sizeof(PREAMBLE) - 1)) return false;
    char *line = text + sizeof(PREAMBLE) - 1;
    const char *end = text + length;
    for (size_t i = 0; i < sizeof(CONSTRUCTORS) / sizeof(*CONSTRUCTORS); i++) {
        char *newline = memchr(line, '\n', (size_t)(end - line));
        size_t bytes = strlen(CONSTRUCTORS[i]);
        if (!newline || (size_t)(newline - line) < bytes) return false;
        memcpy(line, CONSTRUCTORS[i], bytes);
        memset(line + bytes, ' ', (size_t)(newline - line) - bytes);
        line = newline + 1;
    }
    return true;
}

const char *ICLPortTransform(const char *source, size_t size, ICLPortScope scope, char **copy) {
    if (copy) *copy = NULL;
    const Template *entry = identify(source, size, scope);
    if (!entry || !copy) return entry ? entry->name : NULL;
    char *output = malloc(size + 1);
    if (!output) return NULL;
    memcpy(output, source, size);
    output[size] = '\0';
    if (!convertLines(output, size) || !matches(output, size, entry->after)) {
        free(output);
        return NULL;
    }
    *copy = output;
    return entry->name;
}
