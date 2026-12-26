#pragma once
#import <Metal/Metal.h>

// 调用方在提交着色器之前检查设备，再转换源码。静态库不替换任何方法。
FOUNDATION_EXPORT BOOL ICLDriverMatches(id<MTLDevice> device);
FOUNDATION_EXPORT const char *ICLShaderName(NSString *source);
FOUNDATION_EXPORT NSString *ICLShaderSource(id<MTLDevice> device, NSString *source, MTLLanguageVersion language);
