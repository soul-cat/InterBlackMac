#pragma once
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    ICLPortMedia = 1,       // 已在三星复现的九段
    ICLPortAllSources = 2   // 仅供构建阶段核对上游全部十八段
} ICLPortScope;

// source 为单段 UTF-8 MSL 文本，size 不含终止符。未匹配时返回 NULL。
// copy 为空指针时只查名称，否则成功后由调用者 free(*copy)，失败时 *copy 为 NULL。
typedef const char *ICLPortFunction(const char *source, size_t size, ICLPortScope scope, char **copy);
extern ICLPortFunction ICLPortTransform;

#ifdef __cplusplus
}
#endif
