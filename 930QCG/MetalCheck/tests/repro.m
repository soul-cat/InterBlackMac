#import <Metal/Metal.h>
#import "../src/observer.h"
#import <unistd.h>

// 复现基线只使用标准 Metal 与 MPS 运算，不包含源码转换或观察器。
int main(void) {
    @autoreleasepool {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) return EXIT_FAILURE;
        fprintf(stderr, "原生池化进程 %d，设备 %s\n", getpid(), device.name.UTF8String);
        return checkPooling(device);
    }
}
