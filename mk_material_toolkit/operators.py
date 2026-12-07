"""Blender entry points for scan, mapping, previews and batch operations."""
import hashlib
import os

import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty

from . import build, channels, core, transaction, workflow


_index = None
_roots = ()


def clear_cache():
    global _index, _roots
    _index, _roots = None, ()


def root_paths(settings):
    paths = [settings.root, settings.extra, *(item.path for item in settings.extras)]
    return tuple(dict.fromkeys(workflow.canonical(bpy.path.abspath(path)) for path in paths if path))


def settings_config(settings, material, create=False):
    config = next((entry for entry in settings.configs if entry.material == material), None)
    if config is None and create:
        config = settings.configs.add()
        config.material = material
    return config


def current_match(settings):
    return settings.matches[settings.match_index] if settings.match_index < len(settings.matches) else None


def current_row(settings):
    match = current_match(settings)
    return match.rows[match.row_index] if match and match.row_index < len(match.rows) else None


def requested_plans(context):
    settings = context.scene.mkmt
    selected = workflow.selected_slots(context)
    index = _index if _index and root_paths(settings) == _roots else ([], {}, [])
    parsed = {}
    plans = {material: workflow.material_plan(material, settings, index, bpy.path.abspath, parsed)
             for material in selected}
    identity = [(material.session_uid, [(obj.session_uid, slot) for obj, slot in selected[material]], plan)
                for material, plan in plans.items()]
    digest = hashlib.sha256(repr((root_paths(settings), settings.profile, identity)).encode()).hexdigest()
    return plans, digest


def refresh(context):
    settings = context.scene.mkmt
    plans, settings.snapshot = requested_plans(context)
    previous = current_match(settings)
    material = previous.material if previous else None
    row_index = previous.row_index if previous else 0
    settings.matches.clear()
    settings.match_index = 0
    for n, (source, plan) in enumerate(plans.items()):
        match = settings.matches.add()
        match.material, match.path = source, plan["path"]
        match.status = f"{len(plan['bindings'])} 条接线"
        if plan["issues"]:
            match.status += " · " + plan["issues"][0]
        for path in plan["matches"]:
            match.files.add().path = path
        roles = {key: label for key, label, _ in build.ROLES}
        for path, role, channel, encoding, flip in plan["bindings"]:
            wire = match.wires.add()
            detail = f" · {encoding} · {'DirectX' if flip else 'OpenGL'}" if role == "Normal" else ""
            wire.label = f"{roles[role]} · {channel}{detail}"
            wire.path = path
        for entry in plan["rows"]:
            row = match.rows.add()
            for key in ("raw", "image", "label", "status", "source"):
                setattr(row, key, entry[key])
            for path in entry["candidates"]:
                row.files.add().path = path
        if source == material:
            settings.match_index = n
            match.row_index = min(row_index, max(0, len(match.rows) - 1))
    empty = sum(slot.material is None for obj in context.selected_objects if obj.type == "MESH"
                for slot in obj.material_slots)
    lines = workflow.plan_log(plans, empty)
    if _index is not None and root_paths(settings) == _roots:
        txt, images, errors = _index
        lines[:0] = [f"索引 {len(txt)} 个 TXT，{sum(map(len, images.values()))} 张贴图"] + errors
    settings.report = "\n".join(lines)
    return plans


class MKMT_OT_scan(bpy.types.Operator):
    bl_idname = "mkmt.scan"
    bl_label = "扫描 / 刷新索引"

    def execute(self, context):
        global _index, _roots
        _roots = root_paths(context.scene.mkmt)
        if not _roots:
            self.report({"WARNING"}, "请指定至少一个目录")
            return {"CANCELLED"}
        _index = core.scan(_roots)
        refresh(context)
        self.report({"INFO"}, f"扫描完成 · {len(_index[0])} 个 TXT")
        return {"FINISHED"}


class MKMT_OT_refresh(bpy.types.Operator):
    bl_idname = "mkmt.refresh"
    bl_label = "预览所选物体"

    def execute(self, context):
        if not refresh(context):
            self.report({"WARNING"}, "选中的网格没有可用材质槽")
        return {"FINISHED"}


class MKMT_OT_extra(bpy.types.Operator):
    bl_idname = "mkmt.extra"
    bl_label = "附加目录"
    index: IntProperty(default=-1)

    def execute(self, context):
        collection = context.scene.mkmt.extras
        if self.index < 0:
            collection.add()
        elif self.index < len(collection):
            collection.remove(self.index)
        return {"FINISHED"}


class MKMT_OT_txt(bpy.types.Operator):
    bl_idname = "mkmt.txt"
    bl_label = "指定 TXT"
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.txt", options={"HIDDEN"})
    clear: BoolProperty(default=False, options={"SKIP_SAVE"})

    def invoke(self, context, event):
        if self.filepath or self.clear:
            return self.execute(context)
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        settings = context.scene.mkmt
        match = current_match(settings)
        if not match or not match.material:
            self.report({"WARNING"}, "请先预览所选材质并选中一项")
            return {"CANCELLED"}
        if not self.clear:
            try:
                workflow.describe_txt(bpy.path.abspath(self.filepath))
            except workflow.READ_ERRORS as error:
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
        config = settings_config(settings, match.material, create=True)
        config.txt = "" if self.clear else self.filepath
        refresh(context)
        return {"FINISHED"}


class MKMT_OT_binding(bpy.types.Operator):
    bl_idname = "mkmt.binding"
    bl_label = "添加手动接线"
    source: StringProperty()
    remove: BoolProperty(default=False, options={"SKIP_SAVE"})

    def execute(self, context):
        settings = context.scene.mkmt
        match = current_match(settings)
        if not match or not match.material:
            return {"CANCELLED"}
        config = settings_config(settings, match.material, create=True)
        if self.remove:
            if config.binding_index < len(config.bindings):
                config.bindings.remove(config.binding_index)
                config.binding_index = max(0, config.binding_index - 1)
        else:
            entry = config.bindings.add()
            entry.source = self.source
            if len(config.bindings) > 1:
                entry.role = "Custom Mask"
            config.binding_index = len(config.bindings) - 1
        settings.snapshot = ""
        return {"FINISHED"}


class MKMT_OT_inspect(bpy.types.Operator):
    bl_idname = "mkmt.inspect"
    bl_label = "加载到通道分析"
    path: StringProperty()

    def execute(self, context):
        settings = context.scene.mkmt
        try:
            image = channels.load_native(bpy.path.abspath(self.path), "Non-Color")
        except (OSError, RuntimeError) as error:
            settings.report += "\n" + str(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        previous = settings.image
        settings.image, settings.analysis = image, ""
        image["mkmt_inspection"] = True
        if previous and previous.get("mkmt_inspection") and previous.users == 0:
            bpy.data.images.remove(previous)
        return {"FINISHED"}


class MKMT_OT_analyze(bpy.types.Operator):
    bl_idname = "mkmt.analyze"
    bl_label = "计算 RGBA 范围"

    def execute(self, context):
        settings = context.scene.mkmt
        image = settings.image
        if not image:
            self.report({"WARNING"}, "请选择图像")
            return {"CANCELLED"}
        try:
            stats = channels.statistics(channels.rgba(image))
            lines = [f"{image.name} · {image.size[0]} × {image.size[1]} · {image.channels} 通道"]
            for channel, (lo, hi, constant) in stats.items():
                lines.append(f"{channel}: {lo:.6f} – {hi:.6f} · {'接近常量' if constant else '有变化'}")
            settings.analysis = "\n".join(lines)
        except (ValueError, RuntimeError, MemoryError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class MKMT_OT_preview(bpy.types.Operator):
    bl_idname = "mkmt.preview"
    bl_label = "显示图像"
    channel: EnumProperty(items=[(key, key, "") for key in ("ORIGINAL", "R", "G", "B", "A")])

    def execute(self, context):
        settings = context.scene.mkmt
        if not settings.image:
            self.report({"WARNING"}, "请选择图像")
            return {"CANCELLED"}
        previous = settings.preview
        if self.channel == "ORIGINAL":
            shown = settings.image
        else:
            try:
                shown = channels.gray_image(settings.image, self.channel, invert=settings.invert,
                                            gain=settings.gain, normalize=settings.normalize)
            except (ValueError, RuntimeError, MemoryError) as error:
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
        settings.preview = None if self.channel == "ORIGINAL" else shown
        area = context.area
        if context.window and (not area or area.type != "IMAGE_EDITOR"):
            area = next((item for item in context.screen.areas if item.type == "IMAGE_EDITOR"), area)
        if area:
            if area.type != "IMAGE_EDITOR":
                area.type = "IMAGE_EDITOR"
            area.spaces.active.image = shown
            area.spaces.active.show_region_ui = True
            region = next((item for item in area.regions if item.type == "WINDOW"), None)
            if region:
                with context.temp_override(area=area, region=region):
                    if bpy.ops.image.view_all.poll():
                        bpy.ops.image.view_all(fit_view=True)
        if previous and previous != shown and previous.users == 0:
            bpy.data.images.remove(previous)
        return {"FINISHED"}


class MKMT_OT_back(bpy.types.Operator):
    bl_idname = "mkmt.back"
    bl_label = "返回 3D 视图"

    def execute(self, context):
        if context.area and context.area.type == "IMAGE_EDITOR":
            context.area.type = "VIEW_3D"
        return {"FINISHED"}


class MKMT_OT_build(bpy.types.Operator):
    bl_idname = "mkmt.build"
    bl_label = "生成材质副本"
    bl_options = {"REGISTER", "UNDO"}
    active_only: BoolProperty(name="只生成预览列表当前材质")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        settings = context.scene.mkmt
        plans, digest = requested_plans(context)
        if not settings.snapshot or digest != settings.snapshot:
            self.report({"WARNING"}, "选择或配置已改变，请刷新匹配预览")
            return {"CANCELLED"}
        info, images = [], {}
        success, skipped, failed = 0, 0, 0
        match = current_match(settings)
        for source, plan in plans.items():
            if self.active_only and (not match or source != match.material):
                continue
            previous_index = next((i for i, item in enumerate(settings.generated)
                                   if item.source == source), None)
            if previous_index is not None:
                settings.generated.remove(previous_index)
            if not plan["bindings"]:
                info.append(f"跳过 {source.name} · 无可用接线")
                skipped += 1
                continue
            try:
                generated = build.build_copy(source, plan["bindings"], images)
            except Exception as error:
                info.append(f"失败 {source.name} · {error}")
                failed += 1
                continue
            entry = settings.generated.add()
            entry.source, entry.material = source, generated
            info.append(f"成功 {source.name} → {generated.name}")
            success += 1
        build.release_unused(images)
        summary = f"生成 {success} · 跳过 {skipped} · 失败 {failed}"
        settings.report += "\n\n" + "\n".join([summary, *info])
        self.report({"INFO"} if success else {"WARNING"}, summary)
        return {"FINISHED"} if success else {"CANCELLED"}


class MKMT_OT_apply(bpy.types.Operator):
    bl_idname = "mkmt.apply"
    bl_label = "应用生成材质"
    bl_options = {"REGISTER", "UNDO"}
    active_only: BoolProperty(name="只替换活动物体的活动槽")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        settings = context.scene.mkmt
        generated = {item.source: item.material for item in settings.generated if item.source and item.material}
        grouped = workflow.selected_slots(context, self.active_only)
        replacements = [(obj, index, source, generated[source])
                        for source, slots in grouped.items() if source in generated
                        for obj, index in slots]
        try:
            count = transaction.apply(settings, replacements)
        except Exception as error:
            settings.report += "\n应用失败 · " + str(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"已替换 {count} 个材质槽")
        settings.report += f"\n已替换 {count} 个材质槽"
        return {"FINISHED"}


class MKMT_OT_restore(bpy.types.Operator):
    bl_idname = "mkmt.restore"
    bl_label = "恢复材质槽"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.mkmt
        restored, conflicts = transaction.restore(settings)
        status = f"恢复 {restored} · 冲突 {len(conflicts)}"
        settings.auto_status = status
        settings.report += "\n" + "\n".join([status, *conflicts])
        self.report({"WARNING"} if conflicts else {"INFO"}, status)
        return {"FINISHED"} if restored else {"CANCELLED"}


class MKMT_OT_keep(bpy.types.Operator):
    bl_idname = "mkmt.keep"
    bl_label = "保留当前替换并清除恢复记录"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        context.scene.mkmt.journal.clear()
        return {"FINISHED"}


class MKMT_OT_report(bpy.types.Operator):
    bl_idname = "mkmt.report"
    bl_label = "复制完整报告"

    def execute(self, context):
        context.window_manager.clipboard = context.scene.mkmt.report
        self.report({"INFO"}, "已复制报告")
        return {"FINISHED"}


classes = (MKMT_OT_scan, MKMT_OT_refresh, MKMT_OT_extra, MKMT_OT_txt, MKMT_OT_binding,
           MKMT_OT_inspect, MKMT_OT_analyze, MKMT_OT_preview, MKMT_OT_back, MKMT_OT_build,
           MKMT_OT_apply, MKMT_OT_restore, MKMT_OT_keep, MKMT_OT_report)




