"""Match selected material datablocks and stage build plans."""
import csv
import json
import os
from pathlib import Path

from . import core
from .build import effective_role
from .channels import CONSTANTS

PROFILES = {
    "MANUAL": {"rules": {}},
    "BO6": json.loads(Path(__file__).with_name("bo6_character_experimental.json").read_text(encoding="utf-8-sig")),
}
READ_ERRORS = (OSError, UnicodeError, csv.Error, ValueError)


def selected_slots(context, active_only=False):
    grouped = {}
    active = context.object
    for obj in sorted(context.selected_objects, key=lambda item: item.name):
        if obj.type != "MESH" or (active_only and obj != active):
            continue
        for index, slot in enumerate(obj.material_slots):
            if slot.material is not None and (not active_only or index == obj.active_material_index):
                grouped.setdefault(slot.material, []).append((obj, index))
    return grouped


def canonical(path):
    return os.path.normcase(os.path.realpath(path))


def describe_txt(path):
    rows, issues = core.parse(path)
    if not rows:
        raise ValueError("TXT 中没有可用的语义记录")
    return rows, issues


def options(name, images, formats):
    candidates = core.resolve(name, images)
    if len(candidates) <= 1 or not formats:
        return candidates, candidates
    rank = {ext: index for index, ext in enumerate(formats)}
    ranks = [rank.get(Path(p).suffix.lower(), len(rank)) for p in candidates]
    best = min(ranks)
    return [p for p, position in zip(candidates, ranks) if position == best], candidates


def material_plan(material, settings, index, path_resolver, parsed):
    txt_files, images, _ = index
    config = next((item for item in settings.configs if item.material == material), None)
    matches = core.match(material.name, txt_files)
    manual_txt = path_resolver(config.txt) if config and config.txt else ""
    paths = [manual_txt] if manual_txt else matches
    messages, rows = [], []
    bindings = []
    if config:
        for row in config.bindings:
            value = row.source.strip()
            if value:
                normalized = value.lower() if value.startswith("$") else path_resolver(value)
                bindings.append((normalized, row.role, row.channel, row.encoding, row.flip))
    explicit = {effective_role(binding[1]) for binding in bindings}
    path = paths[0] if len(paths) == 1 else ""
    if path:
        if path not in parsed:
            try:
                parsed[path] = describe_txt(path)
            except READ_ERRORS as error:
                parsed[path] = ([], [f"读取失败: {error}"])
        source_rows, issues = parsed[path]
        messages.extend(issues)
    else:
        messages.append("TXT 候选冲突，请选择" if paths else "没有匹配的 TXT")
        source_rows = []

    rules = PROFILES[settings.profile]["rules"]
    formats = ["." + ext.lower().strip().lstrip(".") for ext in settings.preference.split(",") if ext.strip()]
    counts = {}
    for row in source_rows:
        counts[row["semantic"]] = counts.get(row["semantic"], 0) + 1
    for entry in source_rows:
        semantic, name = entry["semantic"], entry["image"]
        rule = rules.get(semantic, {})
        candidates = []
        source = ""
        if name.lower() in CONSTANTS:
            source, status = name.lower(), "内置常量"
        elif name.startswith("$"):
            status = "未确认占位符"
        else:
            preferred, candidates = options(name, images, formats)
            if len(preferred) == 1:
                source = preferred[0]
                status = "按格式优先级选择；存在其他候选" if len(candidates) > 1 else "已定位"
            else:
                status = "贴图冲突" if candidates else "未找到"
        if counts[semantic] > 1:
            status += "；重复语义，仅手动选择"
        elif rule.get("role") and rule["role"] not in explicit and source:
            bindings.append((source, rule["role"], rule["channel"], "RGB", False))
            status += "；配置接线"
        rows.append({**entry, "label": rule.get("label", "未配置语义"),
                     "status": status, "candidates": candidates, "source": source})
    return {"matches": matches, "path": path, "rows": rows, "issues": messages, "bindings": bindings}


def plan_log(items, empty_count=0):
    lines = [f"匹配预览：{len(items)} 个材质，{empty_count} 个空槽"]
    for material, plan in items.items():
        lines.append(f"\n{material.name} · {len(plan['bindings'])} 条接线")
        if plan["path"]:
            lines.append(plan["path"])
        elif plan["matches"]:
            lines.extend("TXT 候选: " + path for path in plan["matches"])
        lines.extend(plan["issues"])
        for row in plan["rows"]:
            lines.append(f"{row['raw']} | {row['image']} | {row['label']} | {row['status']}")
            lines.extend("  " + path for path in row["candidates"])
        for source, role, channel, encoding, flip in plan["bindings"]:
            detail = f" · {encoding} · {'DirectX' if flip else 'OpenGL'}" if role == "Normal" else ""
            lines.append(f"接线 {role} / {channel}{detail}: {source}")
    return lines

