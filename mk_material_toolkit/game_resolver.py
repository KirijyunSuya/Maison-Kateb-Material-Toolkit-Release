"""Decide once for one selected character. Membership never implies shader compatibility."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
import re
import sqlite3

from .asset_index import LocalIndex, asset_hash, name_hash
from .game_profiles import AUTO_VERIFIED, LABELS, LAYOUTS, PROFILES

TOKEN = re.compile(r"(?<![a-z0-9])(x?(?:material|image|model))_([a-f0-9]{10,16})(?![a-f0-9])", re.I)
T10 = re.compile(r"(?<![a-z0-9])(?:body|head|vm)_c_t10_", re.I)
WEI_SAMPLE = re.compile(r"(?:body|head|vm)_c_sat_chn_pl_gold_milsim(?:[^a-z0-9]|$)", re.I)
WARZONE = re.compile(r"(?<![a-z0-9])(?:warzone|wz2)(?![a-z0-9])", re.I)


@dataclass
class Decision:
    outcome: str
    profile: str = ""
    game: str = ""
    origin: str = "未确认首发作品"
    export: str = "未从本地元数据确认"
    summary: str = ""
    details: tuple = ()


def token(value):
    match = TOKEN.search(value)
    return (match[1].lower().lstrip("x"), asset_hash(match[2])) if match else None


def actual_reference(records, tag):
    rows = records.get(tag, ())
    return rows[0] if len(rows) == 1 and not rows[0].startswith("$") else ""


def quantify_index(evidence, index_path, lines):
    if not index_path:
        lines.append("本地哈希索引：未配置，使用所选资产的结构证据")
        return set()
    try:
        hits = LocalIndex(index_path).lookup(evidence)
    except (OSError, ValueError, sqlite3.Error) as error:
        lines.append(f"本地索引不可读，依赖结构证据: {error}")
        return set()

    unique = defaultdict(lambda: defaultdict(set))
    shared = 0
    provenance = set()
    for (kind, digest), games in hits.items():
        for game, sources in games.items():
            provenance.update((game, source, version) for source, version in sources)
        if len(games) == 1:
            unique[next(iter(games))][kind].add(digest)
        else:
            shared += 1
    lines.append(f"本地索引：命中 {len(hits)} 个类型/键；跨游戏共享 {shared} 个，均不计为独占证据")
    for game, kinds in sorted(unique.items()):
        lines.append(f"{LABELS.get(game, game)} 当前索引独占："
                     f"材质 {len(kinds['material'])}，贴图 {len(kinds['image'])}，模型 {len(kinds['model'])}")
    for game, source, version in sorted(provenance)[:18]:
        lines.append(f"快照来源 {game}: {source} @ {version}")
    # Repeated occurrences of the same hash do not count, and images alone
    # are frequently reused. Asset types, selected scope and distinct IDs matter.
    return {game for game, kinds in unique.items()
            if len(kinds["material"]) >= 2 or
            (kinds["material"] and (kinds["model"] or len(kinds["image"]) >= 2))}


def resolve(materials, model_names, export_metadata, roots, asset_index, formats=(), database=""):
    """material tuples are (selected name, optional explicit TXT path)."""
    evidence = defaultdict(set)
    lines = []
    layouts = Counter()
    located = Counter()
    naming = Counter()
    examples = defaultdict(list)
    path_hints = set(model_names)
    total = 0
    uncertain = 0

    for name, explicit in materials:
        if found := token(name):
            kind, key = found
            if kind == "material":
                evidence[kind].add(key)
        try:
            path, rows, notes = asset_index.find_description(name, explicit, formats)
        except (OSError, ValueError, UnicodeError):
            uncertain += 1
            continue
        if not path:
            uncertain += 1
            continue
        total += 1
        path_hints.add(str(Path(path).parent))
        if found := token(Path(path).stem):
            kind, key = found
            if kind == "material":
                evidence[kind].add(key)
        records = defaultdict(list)
        for row in rows:
            records[row["semantic"]].append(row["image"])
            if found := token(row["image"]):
                kind, key = found
                if kind == "image":
                    evidence[kind].add(key)
        for game, companions in LAYOUTS.items():
            spec = PROFILES[game]
            base = actual_reference(records, spec["base"])
            normal = actual_reference(records, spec["normal"])
            if not base or not normal or base.casefold() == normal.casefold() or not companions.intersection(records):
                continue
            layouts[game] += 1
            if len(examples[game]) < 4:
                examples[game].append(Path(path).name)
            a, _, _ = asset_index.image(base, path, name, formats)
            b, _, _ = asset_index.image(normal, path, name, formats)
            if a and b:
                located[game] += 1
                mat_label = Path(path).stem.lower()
                texture_labels = (Path(a).stem.lower(), Path(b).stem.lower())
                if game == "BO6" and mat_label.startswith("xmaterial_") and all(
                        label.startswith("ximage_") for label in texture_labels):
                    naming[game] += 1
                if game == "BO7" and mat_label.startswith("material_") and all(
                        label.startswith("image_") for label in texture_labels):
                    naming[game] += 1

    for name in model_names:
        if found := token(name):
            kind, key = found
            if kind == "model":
                evidence[kind].add(key)
        # Embedded modern names can be checked at the two documented offsets.
        # A model-only match cannot select or block a profile.
        if re.fullmatch(r"(?:body|head|vm|c)_[a-z0-9_]{8,100}", name, re.I):
            evidence["model"].update(name_hash(name, family) for family in ("treyarch", "iw"))

    lines.insert(0, f"所选材质描述：有效 {total}，未匹配或不明确 {uncertain}")
    for game, count in sorted(layouts.items()):
        spec = PROFILES[game]
        lines.append(f"{LABELS[game]}：{count} 份 TXT 含 {spec['base']} / {spec['normal']} 及同组语义；"
                     f"{located[game]} 对真实贴图路径；{naming[game]} 组符合所见导出命名")
        lines.extend(f"  {item}" for item in examples[game])

    named_games = set()
    if any(T10.search(item) for item in path_hints):
        named_games.add("BO6")
        lines.append("命名佐证：出现 Westpoint 已验证样本使用的人物 t10 标识")
    if any(WEI_SAMPLE.search(item) for item in path_hints):
        named_games.add("BO7")
        lines.append("命名佐证：出现已检查的 Wei Lin Medtac 模型标识")
    export_values = [str(value).strip() for value in export_metadata if str(value).strip()]
    via_wz = next((value for value in export_values if WARZONE.search(value)), "")
    if via_wz or any(WARZONE.search(str(value)) for value in roots):
        exported = via_wz or "Warzone（目录元数据）"
    else:
        exported = ", ".join(dict.fromkeys(export_values)) or "未从本地元数据确认"

    strong_membership = quantify_index(evidence, database, lines)
    affiliation = ", ".join(LABELS[game] for game in sorted(strong_membership))
    origin = f"快照归属证据：{affiliation}；首发作品未确认" if affiliation else "首发作品未单独确认"
    profile_candidates = {game for game, count in layouts.items()
                          if count >= 2 or located[game] or game in strong_membership}
    if len(profile_candidates) > 1:
        return Decision("conflict", origin=origin, export=exported,
                        summary="出现相互冲突的材质布局", details=tuple(lines))
    if profile_candidates:
        game = next(iter(profile_candidates))
        uncertain_origin = bool(strong_membership - {game})
        if uncertain_origin and (game not in AUTO_VERIFIED or located[game] < 2):
            return Decision("conflict", origin=origin, export=exported,
                            summary=f"{LABELS[game]} 布局证据与本地快照归属不一致", details=tuple(lines))
        if game not in AUTO_VERIFIED:
            return Decision("unsupported", game=game, origin=origin, export=exported,
                            summary=f"{LABELS[game]} 布局已识别；自动适配尚未通过实物验证", details=tuple(lines))
        corroborated = (located[game] >= 2 or
                        (located[game] == 1 and (naming[game] or game in named_games or game in strong_membership)))
        if corroborated:
            summary = f"{LABELS[game]} · {layouts[game]} 份结构匹配 / {located[game]} 对实际贴图"
            if uncertain_origin:
                lines.append("多份独立材质与实际贴图确认同一种解码布局；快照归属无法确认首发作品")
                summary += " · 作品归属未确认"
            return Decision("ready", game, "" if uncertain_origin else game, origin, exported, summary, tuple(lines))
    if len(strong_membership) > 1:
        return Decision("conflict", origin=origin, export=exported,
                        summary="多个游戏存在独占快照证据，材质布局不足以判定", details=tuple(lines))
    if strong_membership:
        game = next(iter(strong_membership))
        if game not in AUTO_VERIFIED:
            return Decision("unsupported", game=game, origin=origin, export=exported,
                            summary=f"本地快照指向 {LABELS[game]}；没有可自动采用的适配器", details=tuple(lines))
        return Decision("insufficient", game=game, origin=origin, export=exported,
                        summary=f"角色证据指向 {LABELS[game]}，实际贴图布局证据不足", details=tuple(lines))
    return Decision("insufficient", origin=origin, export=exported,
                    summary="所选材质的实际编码证据不足", details=tuple(lines))


