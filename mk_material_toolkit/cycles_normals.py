"""Opt-in fallback for Cast custom corner normals that shade black in Cycles."""
import bpy

GROUP_KEY = "mkmt_cycles_normals_fallback"
GROUP_NAME = "MKMT · Cycles 导入法线兼容"
NORMAL_ATTRIBUTES = ("custom_normal", ".custom_normal")


def owned_group(group):
    return group is not None and group.get(GROUP_KEY) == 1


def managed_modifiers(obj):
    return [modifier for modifier in obj.modifiers
            if modifier.type == "NODES" and owned_group(modifier.node_group)]


def eligible(context):
    return [obj for obj in context.selected_objects
            if obj.type == "MESH" and obj.is_editable and obj.mode == "OBJECT"]


def create_group():
    group = bpy.data.node_groups.new(GROUP_NAME, "GeometryNodeTree")
    try:
        group[GROUP_KEY] = 1
        for direction in ("INPUT", "OUTPUT"):
            group.interface.new_socket(name="Geometry", in_out=direction,
                                       socket_type="NodeSocketGeometry")
        source = group.nodes.new("NodeGroupInput")
        target = group.nodes.new("NodeGroupOutput")
        source.location = (-340, 0)
        target.location = (340, 0)
        socket = source.outputs["Geometry"]
        for i, name in enumerate(NORMAL_ATTRIBUTES):
            strip = group.nodes.new("GeometryNodeRemoveAttribute")
            strip.inputs["Name"].default_value = name
            strip.location = (-120 + i*215, 0)
            group.links.new(socket, strip.inputs["Geometry"])
            socket = strip.outputs["Geometry"]
        group.links.new(socket, target.inputs["Geometry"])
        return group
    except Exception:
        bpy.data.node_groups.remove(group)
        raise


class MKMT_OT_cycles_normals(bpy.types.Operator):
    bl_idname = "mkmt.cycles_normals"
    bl_label = "添加 Cycles 法线兼容"
    bl_description = "在所选物体的修改器末尾添加可撤销的法线兼容，只在求值时忽略导入的自定义角法线"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        objects = eligible(context)
        candidates = [obj for obj in objects if obj.data.has_custom_normals
                      and any(obj.data.attributes.get(key) is not None for key in NORMAL_ATTRIBUTES)]
        if not candidates:
            self.report({"WARNING"}, "请选择带自定义角法线的可编辑网格")
            return {"CANCELLED"}

        group = None
        created = []
        reenabled = []
        try:
            for obj in candidates:
                existing = managed_modifiers(obj)
                if existing:
                    modifier = existing[-1]
                    if not (modifier.show_render and modifier.show_viewport):
                        reenabled.append((modifier, modifier.show_render, modifier.show_viewport))
                        modifier.show_render = modifier.show_viewport = True
                    continue
                if group is None:
                    group = next((item for item in bpy.data.node_groups if owned_group(item)), None)
                    if group is None:
                        group = create_group()
                modifier = obj.modifiers.new(GROUP_NAME, "NODES")
                created.append((obj, modifier))
                modifier.node_group = group
        except Exception as error:
            for obj, modifier in reversed(created):
                obj.modifiers.remove(modifier)
            for modifier, render, viewport in reenabled:
                modifier.show_render, modifier.show_viewport = render, viewport
            if group is not None and group.users == 0:
                bpy.data.node_groups.remove(group)
            self.report({"ERROR"}, f"未完成修改器添加: {error}")
            return {"CANCELLED"}

        self.report({"INFO"}, f"已添加 {len(created)}，重新启用 {len(reenabled)}，"
                    f"已启用 {len(candidates)-len(created)-len(reenabled)}")
        return {"FINISHED"}


class MKMT_OT_remove_cycles_normals(bpy.types.Operator):
    bl_idname = "mkmt.remove_cycles_normals"
    bl_label = "移除 Cycles 法线兼容"
    bl_description = "移除所选物体上的 MKMT 兼容修改器，恢复使用导入的角法线"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        removed = 0
        for obj in eligible(context):
            for modifier in managed_modifiers(obj):
                obj.modifiers.remove(modifier)
                removed += 1
        if not removed:
            self.report({"WARNING"}, "所选网格没有 MKMT 法线兼容修改器")
            return {"CANCELLED"}
        self.report({"INFO"}, f"已移除 {removed} 个兼容修改器")
        return {"FINISHED"}


classes = (MKMT_OT_cycles_normals, MKMT_OT_remove_cycles_normals)

