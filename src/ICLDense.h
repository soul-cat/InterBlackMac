#pragma once

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

// 仅转换已验证的全连接着色器；copy 为空时只查询名称。
// 成功复制后由调用者释放 *copy；失败时 *copy 为 NULL。
const char *ICLDenseTransform(const char *source, size_t size, char **copy);

#ifdef __cplusplus
}
#endif
