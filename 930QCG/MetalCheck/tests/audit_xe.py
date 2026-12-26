"""核对本机缓存的 Ice Lake 着色器与两个 Xe 发布版本。仅输出统计。"""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
DRIVER = "AppleIntelICLGraphicsMTLDriver"
IMAGE = f"/System/Library/Extensions/{DRIVER}.bundle/Contents/MacOS/{DRIVER}"
UUID = b"455229FE-6C7B-3F38-8115-9634D9A1A0D5"
SAMPLES = {
    "0.4.5": "25b6c72ee23fb71f91384982fb591d6d1e514c73be3fea99831b4559d0ec4faa",
    "0.4.6": "7ae02fe7b6df6e708db1d2670589a46ada45cac1b21c20d7750d9412d5c7a3c3",
}
MARKER = b"air_convert__uint4"
HEADER_COUNT = 18
ADAPTED_COUNT = 9
EXTRA_COUNT = 4
EXTRA_ASM = 9
EXCEPTION = "conv_optimized"
DECLARATION = re.compile(
    rb'^(?:typedef __attribute__[^;]+;|\w+\s+\w+\([^;{}]*?__asm\("air\.[^;]+;)',
    re.MULTILINE,
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def index_sources(strings: list[bytes]) -> dict[str, bytes]:
    shaders: dict[str, bytes] = {}
    for raw in strings:
        if MARKER not in raw:
            continue
        match = re.search(rb"\bkernel\s+void\s+(\w+)", raw)
        if not match:
            raise ValueError("无法定位计算核名称")
        name = match[1].decode("ascii")
        require(name not in shaders, f"重复的着色器 {name}")
        shaders[name] = raw
    require(len(shaders) == HEADER_COUNT, "着色器总数变化")
    return shaders


def read_ice_lake() -> dict[str, bytes]:
    tool = "/usr/bin/dyld_info"
    require(UUID in subprocess.check_output([tool, "-uuid", IMAGE]), "ICL 版本变化")
    raw = subprocess.check_output([tool, "-section", "__TEXT", "__cstring", IMAGE])
    return index_sources(
        [
            line.partition(b'"')[2].rpartition(b'"')[0].replace(b"\\n", b"\n")
            for line in raw.splitlines()
            if MARKER in line
        ]
    )


def read_xe(version: str) -> dict[str, bytes]:
    blob = (BUILD / f"xe-{version}.sample").read_bytes()
    require(hashlib.sha256(blob).hexdigest() == SAMPLES[version], f"版本不符 {version}")
    return index_sources(blob.split(b"\0"))


def read_adapter() -> tuple[bytes, bytes, dict[str, tuple[int, str]]]:
    source = (ROOT / "src/ICLPooling.m").read_text(encoding="utf-8")
    table = re.findall(r'\{(\d+), "([0-9a-f]{64})", "(\w+)"\}', source)
    entries = {name: (int(size), sha) for size, sha, name in table}
    require(len(entries) == len(table) == ADAPTED_COUNT, "方案 B 的指纹表变化")
    headers = []
    for label in ("header", "constructors"):
        block = source.split(f"NSString *{label} = ", 1)[1].split(";\n", 1)[0]
        literals = re.findall(r'@("(?:\\.|[^"\\])*")', block)
        headers.append("".join(map(json.loads, literals)).encode("ascii"))
    return headers[0], headers[1], entries


def check_release(
    old: dict[str, bytes], new: dict[str, bytes], header: bytes, constructors: bytes
) -> int:
    changed = 0
    padded = b"\n".join(
        line.ljust(len(original))
        for original, line in zip(
            header.splitlines(), constructors.splitlines(), strict=True
        )
    )
    for name, shader in old.items():
        require(shader.count(header) == 1, f"旧声明不匹配 {name}")
        require(shader.replace(header, padded) == new[name], f"上游另有改动 {name}")
        changed += sum(x != y for x, y in zip(shader, new[name], strict=True))
    return changed


def find_residual(shaders: dict[str, bytes], header: bytes) -> dict[str, str]:
    residual = {}
    for name, shader in shaders.items():
        require(shader.count(header) == 1, f"ICL 声明不匹配 {name}")
        body = shader.replace(header, b"")
        if b"__asm(" not in body:
            continue
        declarations = b"\n".join(DECLARATION.findall(body))
        require(declarations.count(b"__asm(") == body.count(b"__asm("), name)
        residual[name] = declarations.decode("ascii")
    require(len(residual) == EXTRA_COUNT, "额外汇编着色器数量变化")
    require(
        sum(s.count("__asm(") for s in residual.values()) == EXTRA_ASM, "汇编数量变化"
    )
    return residual


def gradient_hypotheses(gradients: dict[str, str]) -> dict[str, str]:
    """只用来区分语法问题，未验证权重布局，不在适配器中使用。"""
    weights = "conv_gradient_weights_opt"
    optimized = "conv_gradient_opt"
    declared, declarations = re.subn(
        r"(?m)^(\s*)(grad|src) = as_type<float4>",
        r"\1float4 \2 = as_type<float4>",
        gradients[weights],
    )
    channels = [
        rf"_w_h4\.{lane} = weights\[tmp_weight_idx{offset}\];"
        for lane, offset in zip("rgba", ("", r" \+ 1", r" \+ 2", r" \+ 3"), strict=True)
    ]
    vector, blocks = re.subn(
        r"\s+".join(channels),
        "_w_h4 = weights[tmp_weight_idx];",
        gradients[optimized],
    )
    require(declarations == 2 and blocks == len(channels), "梯度分支与预期不符")
    return {weights: declared, optimized: vector}


def check_signatures(
    icl: dict[str, bytes], old: dict[str, bytes], entries: dict[str, tuple[int, str]]
) -> None:
    different = [name for name, shader in icl.items() if shader != old[name]]
    require(different == [EXCEPTION], f"ICL 与 Xe 的差异变化 {different}")
    for name, signature in entries.items():
        source = icl[name]
        require((len(source), hashlib.sha256(source).hexdigest()) == signature, name)
    sys.stdout.write(
        f"ICL 与旧 Xe 全文相同 {len(icl) - len(different)}/{len(icl)}，"
        f"{EXCEPTION} 长度 {len(icl[EXCEPTION])}/{len(old[EXCEPTION])}\n"
    )


def compare() -> dict[str, str | dict[str, str]]:
    icl = read_ice_lake()
    old, new = (read_xe(version) for version in SAMPLES)
    require(icl.keys() == old.keys() == new.keys(), "着色器名称变化")
    header, constructors, entries = read_adapter()
    changed = check_release(old, new, header, constructors)
    check_signatures(icl, old, entries)
    residual = find_residual(icl, header)
    require(entries.keys().isdisjoint(residual), "已适配段含其他汇编声明")
    remaining = icl.keys() - entries.keys() - residual.keys()
    require(all("gradient" in key for key in remaining), "梯度计算核清单变化")
    gradients = {key: icl[key].decode("ascii") for key in sorted(remaining)}
    sys.stdout.write(
        f"共同声明组 {len(icl)}，上游改动 {changed} 字节，"
        f"方案 B 完整指纹匹配 {len(entries)}，另有汇编 {len(residual)} 段\n"
    )
    return {
        "old": header.decode(),
        "new": constructors.decode(),
        "extra": residual,
        "gradients": gradients,
        "hypotheses": gradient_hypotheses(gradients),
    }


if __name__ == "__main__":
    cases = compare()
    sys.stdout.flush()
    subprocess.run(
        [BUILD / "ConversionCheck"], input=json.dumps(cases).encode(), check=True
    )
