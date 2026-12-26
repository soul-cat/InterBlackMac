#include "../src/ICLPort.h"
#include "../src/ICLDense.h"
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

// 构建工具只接收一段独立的 MSL 文本。多读一字节以拒绝超长输入。
enum { MAX_TEMPLATE_LENGTH = 14914, NOT_RECOGNIZED = 2 };

int main(int argc, const char *argv[]) {
    ICLPortScope scope = ICLPortMedia;
    bool dense = argc == 2 && strcmp(argv[1], "--media-dense") == 0;
    if (argc == 2 && strcmp(argv[1], "--all-templates") == 0) scope = ICLPortAllSources;
    else if (argc != 1 && !dense) {
        fputs("用法为 ICLPortBuild [--media-dense | --all-templates]，从标准输入读取单段 MSL\n", stderr);
        return EXIT_FAILURE;
    }
    char source[MAX_TEMPLATE_LENGTH + 1];
    size_t length = fread(source, 1, sizeof(source), stdin);
    if (ferror(stdin)) return EXIT_FAILURE;
    char *output = NULL;
    const char *kernel = ICLPortTransform(source, length, scope, &output);
    if (!kernel && dense) kernel = ICLDenseTransform(source, length, &output);
    if (!kernel) {
        fputs("输入不在当前作用域的已核对模板中，没有输出\n", stderr);
        return NOT_RECOGNIZED;
    }
    size_t written = fwrite(output, 1, length, stdout);
    free(output);
    if (written != length || fflush(stdout)) return EXIT_FAILURE;
    fprintf(stderr, "完成 %s，%zu 字节\n", kernel, written);
    return EXIT_SUCCESS;
}
