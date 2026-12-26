"""独立全连接实验。输入必须是已做四行转换的指定 MSL 文本。"""

import hashlib

INPUT = "4633662dc5a474b68f0f76a05c9698ee2173631a67d33792fd6161c01fc69186"
OUTPUT = "28b0f8ffb42b3dc2e30e8af45c30696e50a661af7c43ee5c2e3769931bb68d93"
LINES = 4
DECLARATIONS = ((27, "uint", "ru"), (31, "ushort", "rh"))


def helper(scalar: str, name: str) -> bytes:
    # 8×8 权重块，每行 8 列，16 个通道分摊奇偶行。此内核仅取前 4 项。
    return (
        f"inline intel_{scalar}8 {name}(texture2d<{scalar},access::read> t,uint l,uint g,uint y){{\n"
        f"intel_{scalar}8 a={{}};for(uint i=0;i<4&&l<16;i++)"
        "a[i]=t.read(uint2(8*g+l%8,y+l/8+2*i)).x;\nreturn a;}\n"
        f"#define air_media__block__read__{scalar}8(b,w,h,t) {name}(t,simd_lane,group_id.z,y_coord)"
    ).encode("ascii")


def convert_dense(source: bytes) -> bytes:
    if hashlib.sha256(source).hexdigest() != INPUT:
        raise ValueError("不匹配的全连接源码")
    lines = source.split(b"\n")
    for index, scalar, name in DECLARATIONS:
        span = slice(index, index + LINES)
        width = len(b"\n".join(lines[span]))
        lines[span] = helper(scalar, name).ljust(width).split(b"\n")
    converted = b"\n".join(lines)
    if len(converted) != len(source) or hashlib.sha256(converted).hexdigest() != OUTPUT:
        raise ValueError("全连接转换结果不匹配")
    return converted
