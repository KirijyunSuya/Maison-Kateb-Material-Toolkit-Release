bl_info = {
    "name": "Maison Kateb Material Toolkit",
    "author": "Maison Kateb",
    "version": (0, 4, 0),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar > MK Material",
    "description": "Local material inspection and construction",
    "category": "Material",
}

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       IntProperty, PointerProperty, StringProperty)
from bpy.types import PropertyGroup

from .build import ROLES
from . import cycles_normals, operators, restore_game, ui

CHANNELS = [(item, item, "") for item in ("RGB", "R", "G", "B", "A")]


class MKMT_Path(PropertyGroup):
    path: StringProperty(subtype="FILE_PATH")


class MKMT_Binding(PropertyGroup):
    source: StringProperty(name="贴图或常量", subtype="FILE_PATH")
    role: EnumProperty(name="用途", items=ROLES)
    channel: EnumProperty(name="通道", items=CHANNELS)
    encoding: EnumProperty(name="法线编码", items=[
        ("RGB", "标准 RGB", "已编码的切线空间 XYZ"),
        ("RG", "RG / 重建 Z", "R/G 为 UNORM X/Y，重建正 Z")])
    flip: BoolProperty(name="DirectX（反相绿色）")


class MKMT_Config(PropertyGroup):
    material: PointerProperty(type=bpy.types.Material)
    txt: StringProperty(name="手动材质描述", subtype="FILE_PATH")
    bindings: CollectionProperty(type=MKMT_Binding)
    binding_index: IntProperty(min=0)


class MKMT_Row(PropertyGroup):
    raw: StringProperty()
    image: StringProperty()
    label: StringProperty()
    status: StringProperty()
    source: StringProperty()
    files: CollectionProperty(type=MKMT_Path)


class MKMT_Wire(PropertyGroup):
    label: StringProperty()
    path: StringProperty()


class MKMT_Match(PropertyGroup):
    material: PointerProperty(type=bpy.types.Material)
    path: StringProperty()
    status: StringProperty()
    files: CollectionProperty(type=MKMT_Path)
    wires: CollectionProperty(type=MKMT_Wire)
    rows: CollectionProperty(type=MKMT_Row)
    row_index: IntProperty(min=0)


class MKMT_Generated(PropertyGroup):
    source: PointerProperty(type=bpy.types.Material)
    material: PointerProperty(type=bpy.types.Material)


class MKMT_Backup(PropertyGroup):
    object: PointerProperty(type=bpy.types.Object)
    mesh: PointerProperty(type=bpy.types.Mesh)
    original: PointerProperty(type=bpy.types.Material)
    generated: PointerProperty(type=bpy.types.Material)
    index: IntProperty(min=0)
    link: EnumProperty(items=[("DATA", "DATA", ""), ("OBJECT", "OBJECT", "")])


class MKMT_Props(PropertyGroup):
    game: EnumProperty(name="游戏版本", items=restore_game.GAME_ITEMS, default="AUTO")
    precision: EnumProperty(name="材质还原精度", items=[
        ("STANDARD", "基础还原 · Standard", "使用已验证的基础材质和现有细节层"),
        ("ADVANCED", "高级还原 · Advanced", "在基础上连接已验证的可编辑高级规则"),
    ], default="STANDARD")
    auto_status: StringProperty(options={"SKIP_SAVE"})
    advanced_summary: StringProperty(options={"SKIP_SAVE"})
    hash_index: StringProperty(name="离线哈希索引", subtype="FILE_PATH",
                               description="可选，使用用户主动构建的本地 SQLite 文件")
    detection_summary: StringProperty(options={"SKIP_SAVE"})
    profile_summary: StringProperty(options={"SKIP_SAVE"})
    detection_state: StringProperty(options={"SKIP_SAVE"})
    detected_game: StringProperty(options={"SKIP_SAVE"})
    applied_profile: StringProperty(options={"SKIP_SAVE"})
    root: StringProperty(name="资产目录", subtype="DIR_PATH")
    extra: StringProperty(name="附加贴图库", subtype="DIR_PATH")
    extras: CollectionProperty(type=MKMT_Path)
    preference: StringProperty(name="格式优先级", description="逗号分隔，如 png,tif,dds；留空则同名均列为冲突")
    profile: EnumProperty(name="材质配置", items=[
        ("MANUAL", "通用手动", "由用户指定接线"),
        ("BO6", "BO6 人物装备（实验）", "只自动接入 0x52 RGB")])
    configs: CollectionProperty(type=MKMT_Config)
    matches: CollectionProperty(type=MKMT_Match, options={"SKIP_SAVE"})
    match_index: IntProperty(min=0)
    snapshot: StringProperty(options={"SKIP_SAVE"})
    generated: CollectionProperty(type=MKMT_Generated)
    # A scene journal keeps material references available for Undo and explicit restore.
    journal: CollectionProperty(type=MKMT_Backup)
    report: StringProperty(options={"SKIP_SAVE"})
    image: PointerProperty(name="分析图像", type=bpy.types.Image)
    preview: PointerProperty(type=bpy.types.Image, options={"SKIP_SAVE"})
    invert: BoolProperty(name="反相")
    gain: FloatProperty(name="增益", min=0, soft_max=4, default=1)
    normalize: BoolProperty(name="归一化")
    analysis: StringProperty(options={"SKIP_SAVE"})


classes = (MKMT_Path, MKMT_Binding, MKMT_Config, MKMT_Row, MKMT_Wire, MKMT_Match,
           MKMT_Generated, MKMT_Backup, MKMT_Props, *operators.classes,
           restore_game.MKMT_OT_restore_game, *cycles_normals.classes, *ui.classes)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.mkmt = PointerProperty(type=MKMT_Props)


def unregister():
    operators.clear_cache()
    del bpy.types.Scene.mkmt
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)





