"""Native Blender panels for matching, inspection and building."""
import bpy

from .build import ROLES
from .operators import current_match, current_row, settings_config


class MKMT_UL_matches(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row()
        row.label(text=item.material.name if item.material else "材质已删除", icon="MATERIAL")
        row.label(text=item.status)


class MKMT_UL_rows(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.label(text=f"{item.raw} · {item.image}")


class MKMT_UL_bindings(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        labels = {key: name for key, name, _ in ROLES}
        layout.label(text=f"{labels[item.role]} · {item.channel}")


def read_field(layout, item, key):
    row = layout.row()
    row.enabled = False
    row.prop(item, key, text="")


def report_button(layout, settings):
    if settings.report:
        layout.operator("mkmt.report", icon="COPYDOWN")


class MKMT_PT_main(bpy.types.Panel):
    bl_label = "MK Material"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MK Material"

    def draw(self, context):
        settings = context.scene.mkmt
        layout = self.layout
        layout.prop(settings, "game")
        layout.prop(settings, "precision")
        layout.prop(settings, "root")
        layout.prop(settings, "extra")
        row = layout.row()
        row.scale_y = 1.45
        row.enabled = not bool(settings.journal)
        row.operator("mkmt.restore_game", icon="MATERIAL")
        row = layout.row()
        row.enabled = bool(settings.journal)
        row.operator("mkmt.restore", text="恢复原材质", icon="LOOP_BACK")
        if settings.detection_summary:
            layout.label(text=settings.detection_summary)
        if settings.profile_summary:
            layout.label(text=settings.profile_summary)
        if settings.advanced_summary:
            layout.label(text=settings.advanced_summary)
        if settings.auto_status:
            for status in settings.auto_status.split(" · "):
                layout.label(text=status)
        report_button(layout, settings)


class MKMT_PT_advanced(bpy.types.Panel):
    bl_label = "高级工具"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MK Material"
    bl_parent_id = "MKMT_PT_main"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.scene.mkmt
        layout = self.layout
        for index, entry in enumerate(settings.extras):
            row = layout.row(align=True)
            row.prop(entry, "path", text="贴图库")
            row.operator("mkmt.extra", text="", icon="X").index = index
        layout.operator("mkmt.extra", text="添加贴图库", icon="ADD")
        box = layout.box()
        box.label(text="Cycles：导入网格发黑")
        box.operator("mkmt.cycles_normals", icon="MOD_NORMALEDIT")
        box.operator("mkmt.remove_cycles_normals", icon="LOOP_BACK")
        layout.prop(settings, "hash_index")
        layout.prop(settings, "profile")
        layout.prop(settings, "preference")
        row = layout.row(align=True)
        row.operator("mkmt.scan", icon="FILE_REFRESH")
        row.operator("mkmt.refresh", icon="VIEWZOOM")


class MKMT_PT_match(bpy.types.Panel):
    bl_label = "材质匹配与接线"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MK Material"
    bl_parent_id = "MKMT_PT_advanced"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.scene.mkmt
        layout = self.layout
        if not settings.matches:
            layout.label(text="选中网格后预览")
            return
        layout.template_list("MKMT_UL_matches", "", settings, "matches", settings, "match_index", rows=4)
        match = current_match(settings)
        if not match or not match.material:
            return
        config = settings_config(settings, match.material)
        if match.path:
            read_field(layout, match, "path")
        actions = layout.row(align=True)
        actions.operator("mkmt.txt", icon="FILEBROWSER")
        if config and config.txt:
            actions.operator("mkmt.txt", text="恢复自动", icon="LOOP_BACK").clear = True
        if len(match.files) > 1:
            box = layout.box()
            box.label(text="TXT 候选")
            for item in match.files:
                read_field(box, item, "path")
                box.operator("mkmt.txt", text="选择此 TXT").filepath = item.path
        if len(match.rows):
            layout.template_list("MKMT_UL_rows", "", match, "rows", match, "row_index", rows=4)
            row = current_row(settings)
            if row:
                box = layout.box()
                box.label(text=row.label)
                box.label(text=row.status)
                if row.source.startswith("$"):
                    box.operator("mkmt.binding", text=f"接入 {row.source}", icon="ADD").source = row.source
                for item in row.files:
                    read_field(box, item, "path")
                    actions = box.row(align=True)
                    actions.operator("mkmt.inspect", text="分析", icon="IMAGE_DATA").path = item.path
                    actions.operator("mkmt.binding", text="接入此贴图", icon="ADD").source = item.path
        box = layout.box()
        box.operator("mkmt.binding", text="添加自选文件或常量", icon="ADD")
        if config and len(config.bindings):
            box.template_list("MKMT_UL_bindings", "", config, "bindings", config, "binding_index", rows=2)
            if config.binding_index < len(config.bindings):
                binding = config.bindings[config.binding_index]
                box.prop(binding, "source")
                box.prop(binding, "role")
                box.prop(binding, "channel")
                if binding.role == "Normal":
                    box.prop(binding, "encoding")
                    box.prop(binding, "flip")
                box.operator("mkmt.binding", text="移除此接线", icon="REMOVE").remove = True


def draw_analysis(layout, settings):
    layout.prop(settings, "image")
    layout.operator("mkmt.analyze", icon="IMAGE_DATA")
    if not settings.image:
        return
    layout.prop(settings, "invert")
    layout.prop(settings, "gain")
    layout.prop(settings, "normalize")
    row = layout.row(align=True)
    for channel in ("ORIGINAL", "R", "G", "B", "A"):
        row.operator("mkmt.preview", text="原图" if channel == "ORIGINAL" else channel).channel = channel
    for line in settings.analysis.splitlines():
        layout.label(text=line)


class MKMT_PT_analysis(bpy.types.Panel):
    bl_label = "RGBA 通道分析"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MK Material"
    bl_parent_id = "MKMT_PT_advanced"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        draw_analysis(self.layout, context.scene.mkmt)


class MKMT_PT_image(bpy.types.Panel):
    bl_label = "RGBA 通道分析"
    bl_space_type = "IMAGE_EDITOR"
    bl_region_type = "UI"
    bl_category = "MK Material"

    def draw(self, context):
        draw_analysis(self.layout, context.scene.mkmt)
        self.layout.operator("mkmt.back", icon="VIEW3D")


class MKMT_PT_build(bpy.types.Panel):
    bl_label = "生成、应用与恢复"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "MK Material"
    bl_parent_id = "MKMT_PT_advanced"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.scene.mkmt
        layout = self.layout
        layout.operator("mkmt.refresh", text="刷新接线预览", icon="VIEWZOOM")
        row = layout.column(align=True)
        row.enabled = bool(settings.snapshot and len(settings.matches))
        row.operator("mkmt.build", text="生成列表当前材质副本").active_only = True
        row.operator("mkmt.build", text="批量生成材质副本").active_only = False
        match = current_match(settings)
        if match and len(match.wires):
            preview = layout.box()
            for item in match.wires:
                preview.label(text=item.label)
                read_field(preview, item, "path")
        if len(settings.generated):
            layout.label(text=f"可应用的副本：{len(settings.generated)}")
            row = layout.column(align=True)
            row.enabled = not len(settings.journal)
            row.operator("mkmt.apply", text="替换活动材质槽").active_only = True
            row.operator("mkmt.apply", text="替换所选物体的材质槽").active_only = False
        if len(settings.journal):
            layout.label(text=f"可恢复的材质槽：{len(settings.journal)}")
            layout.operator("mkmt.restore", icon="LOOP_BACK")
            layout.operator("mkmt.keep")
        report_button(layout, settings)


classes = (MKMT_UL_matches, MKMT_UL_rows, MKMT_UL_bindings, MKMT_PT_main, MKMT_PT_advanced,
           MKMT_PT_match, MKMT_PT_analysis, MKMT_PT_image, MKMT_PT_build)






