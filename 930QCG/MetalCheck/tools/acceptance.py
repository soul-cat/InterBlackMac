"""离线核对预热和照片任务中的 Metal 编译记录。"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PREHEAT_TASK = "com.apple.mediaanalysisd.preheat"
PHOTOS_TASK = "com.apple.mediaanalysisd.photos.full"
TASKS = (
    ("预热", "预热记录", PREHEAT_TASK),
    ("照片", "照片任务记录", PHOTOS_TASK),
)
DURATION_ROUNDING_TOLERANCE = 0.0005
IntervalKey = tuple[int, datetime, datetime]


def parse_timestamp(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def valid_pid(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def read_count(row: Mapping[str, Any], key: str) -> int | None:
    value = row.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def metadata_errors(
    preheat: Mapping[str, Any], activity: Mapping[str, Any]
) -> list[str]:
    errors = []
    markers = (preheat.get("启动标记"), activity.get("启动标记"))
    if any(not isinstance(marker, str) or not marker.strip() for marker in markers):
        errors.append("启动标记缺失")
    elif markers[0] != markers[1]:
        errors.append("两份数据来自不同启动会话")
    builds = (preheat.get("系统构建"), activity.get("系统构建"))
    if any(not isinstance(build, str) or not build.strip() for build in builds):
        errors.append("系统构建缺失")
    elif builds[0] != builds[1]:
        errors.append("两份数据的系统构建不一致")
    for key, label in (("预热缺失起点", "预热"), ("照片任务缺失起点", "照片")):
        if read_count(preheat, key) != 0:
            errors.append(f"{label}任务存在缺失起点")
    return errors


def read_rows(
    data: Mapping[str, Any], key: str, label: str, errors: list[str]
) -> list[Mapping[str, Any]]:
    rows = data.get(key)
    if not isinstance(rows, list) or not rows:
        errors.append(f"{label}任务记录缺失")
        return []
    valid_rows = [row for row in rows if isinstance(row, Mapping)]
    if len(valid_rows) != len(rows):
        errors.append(f"{label}任务记录格式无效")
    return valid_rows


def interval_key(row: Mapping[str, Any]) -> IntervalKey | None:
    pid = row.get("进程")
    start = parse_timestamp(row.get("开始"))
    end = parse_timestamp(row.get("结束"))
    if not valid_pid(pid) or start is None or end is None or end <= start:
        return None
    return pid, start, end


def index_rows(
    rows: list[Mapping[str, Any]], label: str, errors: list[str]
) -> dict[IntervalKey, list[Mapping[str, Any]]]:
    indexed: dict[IntervalKey, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        key = interval_key(row)
        if key is None:
            errors.append(f"{label}任务进程或时间区间无效")
            continue
        indexed[key].append(row)
    for records in indexed.values():
        if len(records) > 1:
            errors.append(f"{label}任务区间重复")
    return indexed


def validate_request_counts(
    native: Mapping[str, Any], compiled: Mapping[str, Any]
) -> tuple[list[str], int, int]:
    names = ("开始记录", "明确成功", "明确失败", "未配对或冲突", "时间倒序")
    counts = {name: read_count(compiled, name) for name in names}
    native_failures = read_count(native, "编译失败日志数")
    if any(value is None for value in (*counts.values(), native_failures)):
        return ["编译计数缺失或格式无效"], 0, 0
    starts = counts["开始记录"]
    successes = counts["明确成功"]
    failures = counts["明确失败"]
    errors = []
    if starts == 0:
        errors.append("任务区间内没有编译请求")
    if successes == 0:
        errors.append("没有显式编译成功记录")
    if failures:
        errors.append("任务区间存在编译失败")
    if counts["未配对或冲突"]:
        errors.append("任务区间存在未配对或冲突请求")
    if counts["时间倒序"]:
        errors.append("任务区间存在时间倒序请求")
    if starts != successes + failures:
        errors.append("任务区间存在遗漏的编译结果")
    if native_failures != failures:
        errors.append("预热审计与编译活动失败数不一致")
    return errors, starts, successes


def validate_interval(
    native: Mapping[str, Any], compiled: Mapping[str, Any]
) -> tuple[list[str], int, int]:
    errors = []
    if native.get("结束方式") != "已完成":
        errors.append("任务区间过期或不完整")
    duration = native.get("耗时秒")
    native_key = interval_key(native)
    if (
        native_key is None
        or isinstance(duration, bool)
        or not isinstance(duration, (int, float))
        or not math.isfinite(duration)
        or duration < 0
    ):
        errors.append("预热审计任务区间无效")
    elif not math.isclose(
        duration,
        (native_key[2] - native_key[1]).total_seconds(),
        abs_tol=DURATION_ROUNDING_TOLERANCE,
    ):
        errors.append("预热审计耗时与开始、结束时间不符")
    request_errors, starts, successes = validate_request_counts(native, compiled)
    return errors + request_errors, starts, successes


def validate_task(
    preheat: Mapping[str, Any],
    activity: Mapping[str, Any],
    task_spec: tuple[str, str, str],
    shared_errors: list[str],
) -> dict[str, Any]:
    label, record_key, task_name = task_spec
    errors = list(shared_errors)
    native_rows = read_rows(preheat, record_key, label, errors)
    tasks = activity.get("按任务")
    compiled_rows = read_task_rows(tasks, task_name, label, errors)
    report = validate_rows(native_rows, compiled_rows, label, errors)
    if not native_rows or not compiled_rows:
        report["拒绝原因"].append(f"{label}任务没有可验收区间")
    if report["拒绝原因"]:
        report["状态"] = "拒绝"
    return report


def read_task_rows(
    tasks: object, task_name: str, label: str, errors: list[str]
) -> list[Mapping[str, Any]]:
    if not isinstance(tasks, Mapping) or not isinstance(tasks.get(task_name), list):
        errors.append(f"编译活动缺少{label}任务记录")
        return []
    return read_rows(tasks, task_name, label, errors)


def validate_rows(
    native_rows: list[Mapping[str, Any]],
    compiled_rows: list[Mapping[str, Any]],
    label: str,
    errors: list[str],
) -> dict[str, Any]:
    native_index = index_rows(native_rows, f"预热审计{label}", errors)
    compiled_index = index_rows(compiled_rows, f"编译活动{label}", errors)
    if set(native_index) != set(compiled_index):
        errors.append(f"{label}任务的编译区间缺失、越界或时间不匹配")
    total_starts, total_successes, matched = 0, 0, 0
    for key, native_group in native_index.items():
        compiled_group = compiled_index.get(key, [])
        if len(native_group) != 1 or len(compiled_group) != 1:
            continue
        interval_errors, starts, successes = validate_interval(
            native_group[0], compiled_group[0]
        )
        errors.extend(interval_errors)
        total_starts += starts
        total_successes += successes
        matched += 1
    return {
        "状态": "拒绝" if errors else "通过",
        "任务": label,
        "匹配区间数": matched,
        "编译请求数": total_starts,
        "明确成功数": total_successes,
        "拒绝原因": errors,
    }


def evaluate(preheat: dict, activity: dict) -> dict:
    if not isinstance(preheat, dict) or not isinstance(activity, dict):
        return {"通过": False, "范围": scope(), "拒绝原因": ["输入必须是 JSON 对象"]}
    shared_errors = metadata_errors(preheat, activity)
    shared_errors.extend(overlap_errors(preheat))
    reports = {
        spec[0]: validate_task(preheat, activity, spec, shared_errors) for spec in TASKS
    }
    return {
        "通过": all(report["状态"] == "通过" for report in reports.values()),
        "范围": scope(),
        "任务": reports,
    }


def overlap_errors(preheat: Mapping[str, Any]) -> list[str]:
    preheat_rows = preheat.get("预热记录")
    photos_rows = preheat.get("照片任务记录")
    if not isinstance(preheat_rows, list) or not isinstance(photos_rows, list):
        return []
    preheat_keys = intervals(preheat_rows)
    photo_keys = intervals(photos_rows)
    for preheat_key in preheat_keys:
        for photo_key in photo_keys:
            if intervals_overlap(preheat_key, photo_key):
                return ["同一 PID 的预热与照片任务区间重叠，证据不独立"]
    return []


def intervals(rows: list[Any]) -> list[IntervalKey]:
    keys = [interval_key(row) for row in rows if isinstance(row, Mapping)]
    return [key for key in keys if key is not None]


def intervals_overlap(left: IntervalKey, right: IntervalKey) -> bool:
    return left[0] == right[0] and max(left[1], right[1]) < min(left[2], right[2])


def scope() -> str:
    return "仅验收两个指定任务区间内可配对的编译记录，不代表驱动、OTA、媒体功能或卡顿已完成。"


def read_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as source:
        value = json.load(source)
    if not isinstance(value, dict):
        raise TypeError(f"文件 {path} 需要包含 JSON 对象")
    return value


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="离线核对媒体任务编译记录")
    parser.add_argument("preheat", type=Path, help="native_preheat.audit JSON")
    parser.add_argument("activity", type=Path, help="compile_activity.main JSON")
    args = parser.parse_args(argv)
    try:
        report = evaluate(read_json(args.preheat), read_json(args.activity))
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as error:
        sys.stderr.write(f"验收输入无效，{error}\n")
        return 2
    sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return 0 if report["通过"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
