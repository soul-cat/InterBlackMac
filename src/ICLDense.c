#include "ICLDense.h"
#include "ICLPort.h"

#include <CommonCrypto/CommonDigest.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum {
    DENSE_SOURCE_SIZE = 6175,
    DENSE_LINE_COUNT = 4,
    DENSE_UINT_LINE = 27,
    DENSE_USHORT_LINE = 31,
    DENSE_HASH_SIZE = CC_SHA256_DIGEST_LENGTH * 2
};

static const char DENSE_NAME[] = "intel_fully_connected_weights_tex_media_block_read_tex";
static const char DENSE_SOURCE_SHA256[] = "3f7d06080aae11ab035ff0df3583658388ad24804d8958cb9b31cb75431615d0";
static const char DENSE_PORT_SHA256[] = "4633662dc5a474b68f0f76a05c9698ee2173631a67d33792fd6161c01fc69186";
static const char DENSE_OUTPUT_SHA256[] = "28b0f8ffb42b3dc2e30e8af45c30696e50a661af7c43ee5c2e3769931bb68d93";
static const char HEX_DIGITS[] = "0123456789abcdef";

typedef struct {
    size_t line;
    const char *type;
    const char *function;
} DenseBlock;

static const DenseBlock DENSE_BLOCKS[] = {
    {DENSE_UINT_LINE, "uint", "ru"},
    {DENSE_USHORT_LINE, "ushort", "rh"}
};

static bool matchesSha256(const char *source, size_t size, const char *expected) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    if (strlen(expected) != DENSE_HASH_SIZE) return false;
    CC_SHA256(source, (CC_LONG)size, digest);
    for (size_t index = 0; index < sizeof(digest); index++) {
        if (expected[index * 2] != HEX_DIGITS[digest[index] >> 4] ||
            expected[index * 2 + 1] != HEX_DIGITS[digest[index] & 15]) return false;
    }
    return true;
}

static char *locateBlock(char *source, size_t size, const DenseBlock *block,
                         size_t *width) {
    char *cursor = source;
    char *limit = source + size;
    for (size_t line = 0; line < block->line; line++) {
        char *newline = memchr(cursor, '\n', (size_t)(limit - cursor));
        if (!newline) return NULL;
        cursor = newline + 1;
    }
    char *blockStart = cursor;
    for (size_t line = 0; line < DENSE_LINE_COUNT; line++) {
        char *newline = memchr(cursor, '\n', (size_t)(limit - cursor));
        if (!newline) return NULL;
        if (line + 1 < DENSE_LINE_COUNT) cursor = newline + 1;
        else *width = (size_t)(newline - blockStart);
    }
    return blockStart;
}

static bool replaceBlock(char *source, size_t size, const DenseBlock *block) {
    size_t width = 0;
    char helper[512];
    char *start = locateBlock(source, size, block, &width);
    if (!start) return false;
    int length = snprintf(helper, sizeof(helper),
        "inline intel_%s8 %s(texture2d<%s,access::read> t,uint l,uint g,uint y){\n"
        "intel_%s8 a={};for(uint i=0;i<4&&l<16;i++)a[i]=t.read(uint2(8*g+l%%8,y+l/8+2*i)).x;\n"
        "return a;}\n"
        "#define air_media__block__read__%s8(b,w,h,t) %s(t,simd_lane,group_id.z,y_coord)",
        block->type, block->function, block->type, block->type, block->type, block->function);
    if (length < 0 || (size_t)length >= sizeof(helper) || (size_t)length > width) return false;
    memcpy(start, helper, (size_t)length);
    memset(start + length, ' ', width - (size_t)length);
    return true;
}

const char *ICLDenseTransform(const char *source, size_t size, char **copy) {
    if (copy) *copy = NULL;
    if (!source || size != DENSE_SOURCE_SIZE || !matchesSha256(source, size, DENSE_SOURCE_SHA256)) return NULL;
    const char *name = ICLPortTransform(source, size, ICLPortAllSources, NULL);
    if (!name || strcmp(name, DENSE_NAME) != 0) return NULL;
    if (!copy) return DENSE_NAME;
    char *output = NULL;
    name = ICLPortTransform(source, size, ICLPortAllSources, &output);
    if (!name || strcmp(name, DENSE_NAME) != 0 || !output ||
        !matchesSha256(output, size, DENSE_PORT_SHA256)) {
        free(output);
        return NULL;
    }
    for (size_t index = 0; index < sizeof(DENSE_BLOCKS) / sizeof(DENSE_BLOCKS[0]); index++) {
        if (!replaceBlock(output, size, &DENSE_BLOCKS[index])) {
            free(output);
            return NULL;
        }
    }
    if (!matchesSha256(output, size, DENSE_OUTPUT_SHA256)) {
        free(output);
        return NULL;
    }
    *copy = output;
    return DENSE_NAME;
}
