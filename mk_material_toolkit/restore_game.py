"""Resolve a game profile and perform the selected-object restoration in one action."""
import hashlib

import os
from collections import defaultdict
from pathlib import Path
import re

import bpy

from . import advanced_shader, build, channels, core, dds, game_resolver, game_shader, transaction, workflow
from .game_profiles import AUTO_VERIFIED, GAME_ITEMS, LABELS, PROFILES
TITLE = {"complete": "完整还原（配置范围）", "standard": "基础还原", "partial": "部分还原",
         "failed": "还原失败", "skip": "跳过材质", "conflict": "匹配冲突",
         "missing": "缺失贴图", "decode": "解码失败", "unknown": "未知语义",
         "encoding": "通道不适用或编码未确认", "error": "应用失败",
         "placeholder": "已确认常量或占位", "optional": "可选输入不适用",
         "parameter": "缺少游戏参数", "approximation": "可编辑美术参数",
         "advanced": "高级组已连接", "unclassified": "高级分类未确认",
         "fallback": "安全回退"}
HASH = re.compile(r"(?<![0-9a-f])(?:xmaterial|material)_([0-9a-f]{10,})(?![0-9a-f])", re.I)



def normalized_path(path):
    return workflow.canonical(bpy.path.abspath(path))


def root_paths(settings):
    return tuple(dict.fromkeys(normalized_path(value) for value in
                              (settings.root, settings.extra, *(item.path for item in settings.extras))
                              if value))


def hash_id(name):
    match = HASH.search(name)
    return match[1].lower() if match else ""


def model_folder(path):
    parent = Path(path).parent
    return parent.parent if parent.name.casefold() == "_mat_info" else parent


def in_folder(path, folder):
    try:
        Path(path).relative_to(folder)
        return True
    except ValueError:
        return False


def file_digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


class AssetIndex:
    def __init__(self, paths, images):
        self.paths = paths
        self.images = images
        self.parsed = {}
        self.digests = {}
        self.by_hash = defaultdict(list)
        self.by_name = defaultdict(list)
        for path in paths:
            self.by_name[core.normalize(path)].append(path)
            if key := hash_id(Path(path).stem):
                self.by_hash[key].append(path)

    def description(self, path):
        if path not in self.parsed:
            try:
                rows, issues = workflow.describe_txt(path)
                recognized = any(re.fullmatch(r"0x[0-9a-f]+", row["semantic"]) for row in rows)
                if not recognized:
                    raise ValueError("TXT 中没有可识别的材质语义")
                self.parsed[path] = (rows, issues)
            except workflow.READ_ERRORS as error:
                self.parsed[path] = error
        result = self.parsed[path]
        if isinstance(result, Exception):
            raise result
        return result

    def digest(self, path):
        if path not in self.digests:
            self.digests[path] = file_digest(path)
        return self.digests[path]

    def assets_equivalent(self, variants, name, formats):
        # A repeated material hash can belong to more than one model/LOD.
        # Merge only when both its normalized records and resolved bytes agree.
        fingerprints = []
        for path, rows in variants:
            digests = {}
            for reference in {row["image"] for row in rows if not row["image"].startswith("$")}:
                image, status, _ = self.image(reference, path, name, formats)
                if status == "conflict":
                    return False
                try:
                    digests[reference.casefold()] = self.digest(image) if image else None
                except OSError:
                    return False
            fingerprints.append(digests)
        return all(item == fingerprints[0] for item in fingerprints[1:])

    def find_description(self, name, selected="", formats=()):
        if selected:
            path = bpy.path.abspath(selected)
            rows, issues = self.description(path)
            return path, rows, issues
        normal = self.by_name[core.normalize(name)]
        paths = normal or self.by_hash.get(hash_id(name), [])
        direct = [p for p in paths if Path(p).stem.casefold() == name.casefold()]
        candidates = paths
        if direct:
            folders = {model_folder(p) for p in direct}
            candidates = [p for p in paths if model_folder(p) in folders]
        usable, ignored = [], []
        for path in candidates:
            try:
                rows, issues = self.description(path)
            except workflow.READ_ERRORS as error:
                ignored.append(f"{path}: {error}")
            else:
                usable.append((path, rows, issues))
        if not usable:
            return "", [], ignored or ["没有匹配的材质 TXT"]
        signatures = {
            tuple(sorted((row["semantic"], row["image"].casefold()) for row in rows))
            for _, rows, _ in usable
        }
        folders = {}
        for path, rows, _ in usable:
            folders.setdefault(model_folder(path), (path, rows))
        if len(signatures) > 1 or (len(folders) > 1 and not self.assets_equivalent(folders.values(), name, formats)):
            return "", [], ["多个候选 TXT，语义或实际贴图不同", *(path for path, _, _ in usable)]
        usable.sort(key=lambda item: (not Path(item[0]).stem.casefold().endswith("_images"),
                                     Path(item[0]).parent.name.casefold() == "_mat_info",
                                     item[0].casefold()))
        path, rows, issues = usable[0]
        if len(folders) > 1:
            issues = [*issues, f"已核对 {len(folders)} 个模型目录的语义和贴图内容，合并等价候选"]
        return path, rows, issues

    def image(self, reference, txt, material, formats):
        name = reference.replace("\\", "/")
        entries = core.resolve(name, self.images)
        if not entries:
            return "", "missing", []
        if "/" in name:
            wanted = name.casefold().lstrip("./")
            exact = [entry for entry in entries if entry.replace("\\", "/").casefold().endswith("/" + wanted)]
            if exact:
                entries = exact
        asset = model_folder(txt)
        local = [entry for entry in entries if in_folder(entry, asset)]
        if local:
            entries = local
        material_names = {core.normalize(material), core.normalize(txt)}
        per_material = [entry for entry in entries
                        if any(core.normalize(part) in material_names
                               for part in Path(entry).parent.parts)]
        if per_material:
            entries = per_material
        ranks = {value: i for i, value in enumerate(formats)}
        rank = lambda entry: ranks.get(Path(entry).suffix.lower(), len(ranks))
        best_rank = min(map(rank, entries))
        winners = [entry for entry in entries if rank(entry) == best_rank]
        if len(winners) > 1:
            try:
                if len({self.digest(entry) for entry in winners}) != 1:
                    return "", "conflict", winners
            except OSError:
                return "", "conflict", winners
        return winners[0], "", entries


class MaterialPlan:
    def __init__(self, index, original, profile, txt, records, formats, cache):
        self.index, self.original, self.profile = index, original, profile
        self.txt, self.records, self.formats, self.cache = txt, records, formats, cache
        self.assets, self.notes, self.paths = {}, [], []

    def load(self, slot, semantic, space, *, packed=False, ignore_black=False):
        if not semantic:
            return
        refs = self.records.get(semantic, [])
        if not refs:
            if slot in {"base", "normal"}:
                self.notes.append(("missing", f"{semantic} · {slot} 没有记录"))
            return
        if len(refs) != 1:
            self.notes.append(("conflict", f"{semantic} 有重复记录: {', '.join(refs)}"))
            return
        ref = refs[0]
        if ref.lower() in channels.CONSTANTS:
            if slot == "normal":
                self.notes.append(("encoding", f"{semantic} · 主法线占位符 {ref} 没有 AG 数据"))
            elif not (ignore_black and ref.lower() == "$black"):
                self.assets[slot] = channels.CONSTANTS[ref.lower()]
                self.paths.append(f"{semantic} {slot} = {ref}")
            self.notes.append(("placeholder", f"{semantic} {slot} · {ref}"))
            if slot == "base":
                self.notes.append(("encoding", f"{semantic} · 常量基础色没有打包 A"))
            return
        if ref.startswith("$"):
            self.notes.append(("unknown", f"{semantic} · 未确认占位符 {ref}"))
            return
        path, status, candidates = self.index.image(ref, self.txt, self.original.name, self.formats)
        if status:
            if status == "conflict":
                self.notes.append((status, f"{semantic} {ref}\n    " + "\n    ".join(candidates)))
            else:
                self.notes.append((status, f"{semantic} · {ref}"))
            return
        try:
            source = game_shader.load_source(path, space, self.cache)
            info = dds.read_layout(path) if path.lower().endswith(".dds") else None
            requires_packed = packed or slot == "base"
            usable = (info.independent_alpha if info else game_shader.rgba_layout(source, path)) if requires_packed else True
        except (OSError, RuntimeError, ValueError) as error:
            self.notes.append(("decode", f"{semantic} {error}"))
            return
        desc = (f" · DDS {info.codec}; RGB 数据域 {info.channels}; A {info.alpha}"
                if info else f" · {channels.codec(path)}")
        if info and requires_packed and usable:
            sampled = dds.alpha_samples(source)
            if sampled is not None:
                desc += f"；解码 A 样点 {sampled[0]:.3f}–{sampled[1]:.3f}"
        self.paths.append(f"{semantic} {slot} = {path} [已定位并加载{desc}；{space}]")
        if not usable:
            if slot == "base" and info and info.channels == "RGB" and info.alpha == "punch-through":
                message = "BC1 RGB 已接；不使用一位透明 A 推断金属和镜面"
            else:
                message = "没有已验证的独立 RGBA；保留已有安全接线" if not packed else "没有 AG 所需的独立 A；该层不接线"
            self.notes.append(("encoding", f"{semantic} · {message} · {path}"))
            if packed:
                return
        self.assets[slot] = source
        if slot == "base":
            self.assets["base_packed"] = usable

    def decode(self, precision="STANDARD"):
        profile = self.profile
        self.load("base", profile["base"], "sRGB")
        self.load("normal", profile["normal"], "Non-Color", packed=True)
        self.load("opacity", profile.get("opacity"), "sRGB")
        self.load("mask", profile.get("mask"), profile["mask_space"])
        self.load("emission", profile.get("emission"), "sRGB", ignore_black=True)
        self.load("emission_mask", profile.get("emission_mask"), profile.get("emission_mask_space", "sRGB"),
                  ignore_black=True)
        for i, semantic in enumerate(profile["detail"]):
            refs = self.records.get(semantic, ())
            if refs and refs == ["$black"]:
                self.notes.append(("placeholder", f"{semantic} · 细节层缺省 $black"))
                continue
            if refs and refs == ["$white"]:
                self.notes.append(("encoding", f"{semantic} · 细节法线白色占位符没有 AG 数据"))
                continue
            self.load(f"detail{i}", semantic, "Non-Color", packed=True)
        known = {profile.get(key) for key in ("base", "normal", "opacity", "mask", "emission", "emission_mask")}
        known.update(profile["detail"])
        advanced = profile.get("advanced", {})
        overlay = advanced.get("overlay")
        if overlay:
            known.add(overlay)
            if precision == "ADVANCED":
                self.load("overlay", overlay, "Non-Color")
                if overlay in self.records and "overlay" not in self.assets:
                    self.notes.append(("fallback", f"{overlay} · 覆盖色无法解码，使用基础色"))
            elif self.records.get(overlay):
                self.notes.append(("optional", f"{overlay} · 覆盖色仅在 Advanced 提供"))
        if profile.get("detail_enable"):
            semantic = profile["detail_enable"]
            known.add(semantic)
            refs = self.records.get(semantic, ())
            if any(ref.lower() not in channels.CONSTANTS for ref in refs):
                self.notes.append(("unknown", f"{semantic} · 旧版细节启用图待样本验证"))
        for semantic, refs in self.records.items():
            if semantic in known:
                continue
            remaining = [ref for ref in refs if ref.lower() not in channels.CONSTANTS]
            if remaining:
                label = profile.get("known_unmapped", {}).get(semantic, "配置未识别")
                found = []
                for ref in remaining:
                    if not ref.startswith("$"):
                        path, _, _ = self.index.image(ref, self.txt, self.original.name, self.formats)
                        if path:
                            found.append(path)
                suffix = ("\n    " + "\n    ".join(found)) if found else ""
                self.notes.append(("unknown", f"{semantic} · {label} · {', '.join(remaining)}{suffix}"))
        if "emission" in self.assets and self.assets["emission"] != 0:
            light = self.assets["emission"]
            if not isinstance(light, (int, float)) and tuple(light.size) == (1, 1) and max(light.pixels[:3]) == 0:
                self.notes.append(("placeholder", "已解码到 1×1 纯黑发光色；无可见发光颜色"))
            else:
                self.notes.append(("parameter", "发光增益缺少游戏参数；保留可编辑节点，参考默认强度为 0"))
        if any(key.startswith("detail") for key in self.assets) and "mask" not in self.assets:
            self.notes.append(("missing", "细节层缺少可用的细节遮罩，未叠加"))
        aliases = defaultdict(set)
        for semantic, values in self.records.items():
            for value in values:
                if not value.startswith("$"):
                    aliases[value.casefold()].add(semantic)
        for value, semantics in sorted(aliases.items()):
            if len(semantics) > 1:
                self.paths.append(f"复用引用 {value} · {', '.join(sorted(semantics))}；按各自语义处理")

        layers = advanced_shader.classify(self.assets, advanced) if precision == "ADVANCED" else None
        if layers and layers.active:
            if layers.overlay:
                self.notes.append(("approximation", "覆盖强度默认 0，保留基础外观；染色 A/B 为美术参数"))
                image = self.assets["overlay"]
                if isinstance(image, (int, float)) or tuple(image.size) == (1, 1):
                    self.notes.append(("optional", "覆盖遮罩为空间常量，整材质仅有统一权重，无分区染色证据"))
            if layers.detail:
                self.notes.append(("approximation", "UV 缩放默认 1；改变后为 Blender 美术调整"))
            self.notes.append(("unclassified", "已确认复合分支；仍未确认专用皮肤、织物、毛发、眼睛或镜片类别"))
        elif precision == "ADVANCED":
            self.notes.append(("unclassified", "没有已确认的可用高级类别；保持 Standard"))
            self.notes.append(("fallback", "高级规则或所需贴图不足"))
        return layers


def formats_from(settings):
    names = settings.preference.split(",")
    return tuple(dict.fromkeys("." + ext.lower().strip().lstrip(".") for ext in names if ext.strip()))


def remember_generated(settings, original, generated):
    item = next((entry for entry in settings.generated if entry.source == original), None)
    if item is None:
        item = settings.generated.add()
    item.source, item.material = original, generated


def is_generated(material):
    if material.get("mkmt_game_profile"):
        return True
    # Existing v0.2 copies predate metadata. The name and frame identify them together.
    return (" · MKMT" in material.name and material.node_tree is not None
            and any(node.type == "FRAME" and node.label.startswith("MKMT ·")
                    for node in material.node_tree.nodes))


def identify(settings, grouped, roots, index):
    overrides = {entry.material: entry.txt for entry in settings.configs if entry.material and entry.txt}
    names, exports = set(), set()
    for slots in grouped.values():
        for obj, _ in slots:
            names.update((obj.name, obj.data.name))
            if obj.parent:
                names.add(obj.parent.name)
            for field in ("export_source", "Export Source", "source_tool"):
                value = obj.get(field)
                if isinstance(value, str):
                    exports.add(value)
    return game_resolver.resolve(
        [(mat.name, overrides.get(mat, "")) for mat in grouped if not is_generated(mat)],
        sorted(names), sorted(exports), roots, index, formats_from(settings),
        bpy.path.abspath(settings.hash_index) if settings.hash_index else "")


class MKMT_OT_restore_game(bpy.types.Operator):
    bl_idname = "mkmt.restore_game"
    bl_label = "一键还原材质"
    bl_description = "扫描所选资产，按游戏规则生成材质副本并替换所选物体的材质槽"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.mkmt
        if settings.journal:
            self.report({"WARNING"}, "请先恢复上一批替换，或在高级工具中选择保留")
            return {"CANCELLED"}
        grouped = workflow.selected_slots(context)
        roots = root_paths(settings)
        if not grouped or not roots or not any(os.path.isdir(path) for path in roots):
            self.report({"WARNING"}, "请选中带材质槽的网格，并指定有效资产目录")
            return {"CANCELLED"}

        from . import operators
        wm = context.window_manager
        counts = defaultdict(int)
        cache = {}
        global_lines = []
        settings.detection_summary = ""
        settings.profile_summary = ""
        settings.advanced_summary = ""
        settings.detected_game = ""
        settings.applied_profile = ""
        settings.detection_state = ""
        wm.progress_begin(0, len(grouped) + 1)
        try:
            settings.auto_status = "正在扫描资产目录"
            txt, images, errors = core.scan(roots)
            operators._roots, operators._index = roots, (txt, images, errors)
            index = AssetIndex(txt, images)
            global_lines.append(f"索引 {len(txt)} 个 TXT、{sum(map(len, images.values()))} 张贴图")
            global_lines.extend(errors)
            if settings.game == "AUTO":
                settings.auto_status = "正在识别所选人物"
                decision = identify(settings, grouped, roots, index)
                settings.detected_game = decision.game
                settings.detection_state = decision.outcome
                settings.detection_summary = decision.summary
                global_lines.extend([f"自动识别：{LABELS.get(decision.game, '未确认')}",
                                     f"资产归属：{decision.origin}", f"导出来源：{decision.export}",
                                     decision.summary, *decision.details])
                chosen = decision.profile
            else:
                chosen = settings.game
                settings.detection_state = "manual"
                settings.detection_summary = "手动覆盖 · " + LABELS.get(chosen, chosen)
                global_lines.append("手动覆盖不推断资产首发或导出来源")
            profile = PROFILES.get(chosen)
            if not profile or not profile["enabled"]:
                settings.auto_status = "未替换材质 · " + (profile["state"] if profile else "请检查识别报告")
                settings.profile_summary = profile["state"] if profile else "没有可采用的材质配置"
                settings.report = "\n".join([settings.auto_status, *global_lines,
                                                "可在游戏版本下拉菜单中手动选择配置"])
                self.report({"WARNING"}, settings.detection_summary)
                return {"CANCELLED"}

            settings.applied_profile = chosen
            settings.profile_summary = profile["state"]
            global_lines.extend([f"采用材质配置：{profile['label']}", f"验证状态：{profile['state']}",
                                 f"材质还原精度：{settings.precision}",
                                 "应用材质不会改变网格或 Cycles 法线设置"])
            if chosen == "MWIII" and any(obj.data.has_custom_normals for slots in grouped.values() for obj, _ in slots):
                global_lines.append("检测到导入自定义角法线。若仅在 Cycles 中发黑，可从高级工具手动添加可撤销的法线兼容修改器。")
            for i, (original, slots) in enumerate(grouped.items(), 1):
                settings.auto_status = f"正在处理 {i} / {len(grouped)} · {original.name}"
                wm.progress_update(i)
                try:
                    if is_generated(original):
                        lines, tags, result = ["当前槽已采用 MKMT 副本；保留后续编辑"], set(), "skip"
                    else:
                        lines, tags, result = self.restore_one(settings, original, slots, index, chosen, profile, cache)
                except Exception as error:
                    lines, tags, result = [f"{type(error).__name__}: {error}"], {"error"}, "failed"
                counts[result] += 1
                for tag in tags:
                    if tag != result:
                        counts[tag] += 1
                global_lines.extend([f"\n{original.name} · {TITLE[result]}", *lines])
        finally:
            build.release_unused(cache)
            wm.progress_end()

        grades = ("complete", "standard", "partial", "failed", "skip")
        totals = " · ".join(f"{TITLE[tag]} {counts[tag]}" for tag in grades if counts[tag] or tag in ("complete", "failed"))
        totals += f" · 应用 {len(settings.journal)} 槽 · 冲突 {counts['conflict']}"
        settings.auto_status = totals
        groups = ("conflict", "missing", "decode", "unknown", "encoding", "error",
                  "placeholder", "optional", "parameter", "approximation", "advanced", "unclassified", "fallback")
        if settings.precision == "ADVANCED":
            settings.advanced_summary = f"高级组 {counts['advanced']} · 回退 {counts['fallback']}"
        settings.report = "\n".join([totals,
            " · ".join(f"{TITLE[tag]} {counts[tag]}" for tag in groups),
            "同一材质可以有多项诊断", *global_lines])
        if context.area:
            context.area.tag_redraw()
        self.report({"INFO"} if settings.journal else {"WARNING"}, totals)
        return {"FINISHED"} if settings.journal else {"CANCELLED"}

    @staticmethod
    def restore_one(settings, original, slots, index, chosen, profile, cache):
        config = next((entry for entry in settings.configs if entry.material == original), None)
        formats = formats_from(settings)
        try:
            txt, rows, issues = index.find_description(original.name, config.txt if config else "", formats)
        except workflow.READ_ERRORS as error:
            return [f"手动指定的 TXT 无法读取: {error}"], {"missing"}, "failed"
        if not txt:
            ambiguous = bool(issues and issues[0].startswith("多个候选"))
            return issues, {"conflict"} if ambiguous else {"missing"}, "failed"
        lines = ["TXT: " + txt, *issues]
        records = defaultdict(list)
        for row in rows:
            records[row["semantic"]].append(row["image"])
        plan = MaterialPlan(index, original, profile, txt, records, formats, cache)
        layers = plan.decode(settings.precision)
        lines.extend(plan.paths)
        lines.extend(f"{TITLE[tag]}: {message}" for tag, message in plan.notes)
        tags = {tag for tag, _ in plan.notes}
        if "base" not in plan.assets:
            return lines, tags, "failed"
        generated = None
        layer_results = {}
        try:
            generated = game_shader.shader_copy(original, plan.assets, profile, layers, layer_results)
            generated["mkmt_game_profile"] = chosen
            generated["mkmt_precision"] = settings.precision
            transaction.apply(settings, [(obj, slot, original, generated) for obj, slot in slots], append=True)
            remember_generated(settings, original, generated)
        except Exception as error:
            if generated and not any(entry.generated == generated for entry in settings.journal):
                bpy.data.materials.remove(generated)
            return [*lines, str(error)], (tags - {"advanced"}) | {"error"}, "failed"
        for name, error in layer_results.items():
            key = "fallback" if error else "advanced"
            tags.add(key)
            lines.append(f"{TITLE[key]}: {name}" + (f" · {error}，保留该输入的 Standard 路径" if error else ""))
        if chosen not in AUTO_VERIFIED:
            lines.append("参考规则：尚未进行该游戏的实物验收")
        if tags & {"conflict", "decode", "missing", "encoding"}:
            return lines, tags, "partial"
        if chosen not in AUTO_VERIFIED or tags & {"unknown", "parameter", "fallback", "unclassified"}:
            return lines, tags, "standard"
        return lines, tags, "complete"






