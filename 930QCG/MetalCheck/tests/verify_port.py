"""用系统中的源码交叉检查构建工具和应用模块。只保存长度与摘要。"""

import ctypes as ct
import hashlib
import json
import subprocess
import sys
from functools import cache

from audit_xe import BUILD, UUID, read_adapter, read_ice_lake, require
from dense_read import DECLARATIONS, LINES, convert_dense

BINARY = BUILD / "ICLShaderPort.bundle/Contents/MacOS/ICLShaderPort"
TOOL = BUILD / "ICLPortBuild"
MANIFEST = BUILD / "ICLPort-25G450.json"
MEDIA = 1
ALL_SOURCES = 2
DENSE_KERNEL = "intel_fully_connected_weights_tex_media_block_read_tex"
REJECTED = 2
BYTES_CHANGED = 268
DIGEST = "3845a2842ccbd08536b4573981664422e0245bfb86f3cbb17571b2a01df4b212"


@cache
def load_module() -> tuple[ct.CDLL, ct.CDLL]:
    plugin = ct.CDLL(str(BINARY))
    library = ct.CDLL(None)
    function = plugin.ICLPortTransform
    function.argtypes = [ct.c_char_p, ct.c_size_t, ct.c_int, ct.POINTER(ct.c_void_p)]
    function.restype = ct.c_char_p
    plugin.ICLDenseTransform.argtypes = [
        ct.c_char_p,
        ct.c_size_t,
        ct.POINTER(ct.c_void_p),
    ]
    plugin.ICLDenseTransform.restype = ct.c_char_p
    free = library.free
    free.argtypes = [ct.c_void_p]
    free.restype = None
    return plugin, library


def transform(source: bytes, scope: int) -> tuple[str | None, bytes | None]:
    plugin, library = load_module()
    output = ct.c_void_p()
    name = plugin.ICLPortTransform(source, len(source), scope, ct.byref(output))
    if not name:
        require(not output.value, "拒绝的输入不应产生输出")
        return None, None
    require(bool(output.value), "已接受输入缺少输出")
    try:
        raw = ct.string_at(output, len(source) + 1)
        require(raw[-1] == 0, "输出未正确终止")
        return name.decode("ascii"), raw[:-1]
    finally:
        library.free(output)


def run_builder(source: bytes, option: str | None = None) -> bytes | None:
    args = [str(TOOL)] + ([option] if option else [])
    run = subprocess.run(args, input=source, capture_output=True, check=False)
    if run.returncode == REJECTED:
        require(not run.stdout, "拒绝输入时输出应为空")
        return None
    run.check_returncode()
    return run.stdout


def check_one(
    name: str, source: bytes, media: bool, headers: tuple[bytes, bytes]
) -> bytes:
    old, new = headers
    expected = source.replace(old, new)
    require(transform(source, ALL_SOURCES) == (name, expected), f"模块输出错误 {name}")
    require(
        run_builder(source, "--all-templates") == expected, f"构建工具输出错误 {name}"
    )
    selected = (name, expected) if media else (None, None)
    require(transform(source, MEDIA) == selected, f"媒体名单错误 {name}")
    require(run_builder(source) == selected[1], f"构建范围错误 {name}")
    if name != DENSE_KERNEL:
        require(
            run_builder(source, "--media-dense") == selected[1], f"扩展范围错误 {name}"
        )
    changed = sum(a != b for a, b in zip(source, expected, strict=True))
    require(changed == BYTES_CHANGED, f"变更字节数错误 {name}")
    for invalid in (source[:-1], source[:-1] + bytes([source[-1] ^ 1]), expected):
        require(transform(invalid, ALL_SOURCES) == (None, None), f"误处理 {name}")
        require(
            run_builder(invalid, "--all-templates") is None, f"构建工具误处理 {name}"
        )
        require(run_builder(invalid, "--media-dense") is None, f"扩展工具误处理 {name}")
    return expected


def check_dense_module(source: bytes, expected: bytes) -> None:
    plugin, library = load_module()
    convert = plugin.ICLDenseTransform
    name = convert(source, len(source), None)
    require(name == DENSE_KERNEL.encode("ascii"), "全连接查询名称不匹配")
    ptr = ct.c_void_p()
    actual = convert(source, len(source), ct.byref(ptr))
    try:
        require(actual == name and bool(ptr.value), "全连接模块没有返回有效副本")
        require(
            ct.string_at(ptr, len(source) + 1) == expected + b"\0", "全连接模块输出错误"
        )
    finally:
        library.free(ptr)
    for bad in (source[:-1], source[:-1] + bytes([source[-1] ^ 1]), expected):
        ptr = ct.c_void_p(1)
        actual = convert(bad, len(bad), ct.byref(ptr))
        require(actual is None and not ptr.value, "不匹配时未清空全连接输出")


def check_dense(source: bytes, converted: bytes) -> str:
    experimental = convert_dense(converted)
    check_dense_module(source, experimental)
    require(
        run_builder(source, "--media-dense") == experimental,
        "第十段输出与实测算法不一致",
    )
    require(run_builder(experimental, "--media-dense") is None, "第十段被二次转换")
    require(len(source) == len(experimental), "全连接实验长度错误")
    require(b"__asm(" not in experimental, "仍含旧声明")
    start = DECLARATIONS[-1][0] + LINES
    require(
        source.splitlines()[start:] == experimental.splitlines()[start:], "计算正文变化"
    )
    for invalid in (source, converted[1:], experimental):
        try:
            convert_dense(invalid)
        except ValueError:
            continue
        raise ValueError("全连接实验不应接受不匹配或已处理的源码")
    return hashlib.sha256(experimental).hexdigest()


def check_host() -> None:
    run = subprocess.run(
        [BUILD / "PortCheck", "basic"], capture_output=True, text=True, check=True
    )
    require("本进程已加载 local.930qcg.ICLShaderPort" in run.stderr, "宿主未加载模块")
    require("失败 0，改用向量构造 0" in run.stderr, "普通 Metal 计算不应发生转换")


def pad_header(old: bytes, constructors: bytes) -> bytes:
    return b"\n".join(
        line.ljust(len(original))
        for original, line in zip(
            old.splitlines(), constructors.splitlines(), strict=True
        )
    )


def inspect_sources() -> list[dict[str, str | int | None]]:
    shaders = read_ice_lake()
    old, constructors, entries = read_adapter()
    padded = pad_header(old, constructors)
    records = []
    require(DENSE_KERNEL in shaders.keys() - entries.keys(), "全连接实验范围变化")
    for name, source in shaders.items():
        output = check_one(name, source, name in entries, (old, padded))
        after = hashlib.sha256(output).hexdigest()
        dense = check_dense(source, output) if name == DENSE_KERNEL else after
        records.append(
            {
                "kernel": name,
                "media": name in entries,
                "length": len(output),
                "before": hashlib.sha256(source).hexdigest(),
                "after": after,
                "media_dense": dense
                if name in entries or name == DENSE_KERNEL
                else None,
            }
        )
    require(entries.keys() <= shaders.keys(), "媒体清单不完整")
    require(
        transform(next(iter(shaders.values())), 0) == (None, None), "未知模式未拒绝"
    )
    require(run_builder(b"", "--all-templates") is None, "空输入未拒绝")
    return records


def verify() -> None:
    records = inspect_sources()
    hashes = sorted(bytes.fromhex(str(entry["after"])) for entry in records)
    require(hashlib.sha256(b"".join(hashes)).hexdigest() == DIGEST, "输出摘要集合变化")
    check_host()
    selected = sum(bool(entry["media"]) for entry in records)
    extended = sum(bool(entry["media_dense"]) for entry in records)
    require(extended == selected + 1, "扩展范围必须仅新增全连接模板")
    report = {"build": "25G450", "driver_uuid": UUID.decode(), "shaders": records}
    MANIFEST.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(
        f"模块和构建工具通过 {len(records)} 段检验。默认 {selected} 段，"
        f"显式启用全连接修正后 {extended} 段。逐段拒绝截断、同长变更与二次转换。宿主加载通过。\n"
    )


if __name__ == "__main__":
    verify()
