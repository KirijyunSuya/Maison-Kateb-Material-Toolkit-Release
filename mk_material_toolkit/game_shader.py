"""Independent native shader for traced game texture layouts."""
import os
import bpy

from . import advanced_shader, dds
from .channels import CONSTANTS, load_native


def rgba_layout(image, path):
    """Reject sources that cannot contain the independent packed channels."""
    suffix = os.path.splitext(path)[1].lower()
    if suffix == ".dds":
        return dds.read_layout(path).independent_alpha
    if suffix == ".png":
        with open(path, "rb") as stream:
            return stream.read(26)[25:26] == b"\x06"
    return image.depth in {32, 64, 128} and image.channels == 4


def load_source(path, space, cache):
    if path in CONSTANTS:
        return CONSTANTS[path]
    key = (os.path.normcase(os.path.abspath(path)), space)
    if key not in cache:
        image = load_native(path, space)
        image.alpha_mode = "CHANNEL_PACKED"
        cache[key] = image
    return cache[key]


class Graph:
    def __init__(self, material, label):
        if material.node_tree is None:
            material.use_nodes = True
        self.tree = material.node_tree
        previous = next((n for n in self.tree.nodes
                         if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
        max_x = max((getattr(n, "location_absolute", n.location).x + n.width
                     for n in self.tree.nodes), default=0)
        self.frame = self.tree.nodes.new("NodeFrame")
        self.frame.label = label
        self.frame.location = (max_x + 160, 80)
        self.offsets = {}
        self.shader = self.node("ShaderNodeBsdfPrincipled", "游戏材质", 10)
        output = self.node("ShaderNodeOutputMaterial", "MKMT", 12)
        output.is_active_output = True
        self.connect(self.shader.outputs[0], output.inputs["Surface"])
        if previous:
            for name in ("Volume", "Displacement"):
                if previous.inputs[name].is_linked:
                    self.connect(previous.inputs[name].links[0].from_socket, output.inputs[name])

    def node(self, kind, label, col):
        node = self.tree.nodes.new(kind)
        node.parent = self.frame
        node.label = label
        row = self.offsets.get(col, 0)
        node.location = (col * 235, -row * (330 if col == 0 else 220))
        self.offsets[col] = row + 1
        return node

    def connect(self, source, target):
        if isinstance(source, (list, tuple, int, float)):
            target.default_value = source
        else:
            self.tree.links.new(source, target)

    def scalar(self, operation, a, b, label, col=4, clamp=False):
        node = self.node("ShaderNodeMath", label, col)
        node.operation, node.use_clamp = operation, clamp
        self.connect(a, node.inputs[0])
        self.connect(b, node.inputs[1])
        return node.outputs[0]

    def color_mix(self, mode, a, b, factor, label, col=7):
        node = self.node("ShaderNodeMixRGB", label, col)
        node.blend_type = mode
        for value, socket in zip((factor, a, b), node.inputs):
            self.connect(value, socket)
        return node.outputs[0]

    def texture(self, value, label):
        if isinstance(value, (int, float)):
            return (value, value, value, 1), None
        node = self.node("ShaderNodeTexImage", label, 0)
        node.image = value
        return node.outputs["Color"], node.outputs["Alpha"]

    def split(self, color, label):
        if isinstance(color, tuple):
            return color[:3]
        node = self.node("ShaderNodeSeparateColor", label, 1)
        self.connect(color, node.inputs[0])
        return tuple(node.outputs[k] for k in ("Red", "Green", "Blue"))

    def normal_and_roughness(self, color, alpha, label, profile):
        red, green, blue = self.split(color, f"{label} · R/G/B")
        if profile["normal_layout"] != "AG_Z1_DX" or profile["roughness"] != "one_minus_r":
            raise ValueError("配置包含未知的法线或粗糙度编码")
        y = self.scalar("SUBTRACT", 1, green, f"{label} · 1−G", 2)
        encoded = self.node("ShaderNodeCombineColor", f"{label} · A / 1−G / 1", 3)
        for value, socket in zip((alpha, y, 1), encoded.inputs):
            self.connect(value, socket)
        roughness = self.scalar("SUBTRACT", 1, red, f"{label} · 1−R", 3, clamp=True)
        return encoded.outputs[0], roughness, y, blue

    def plug(self, key, source):
        self.connect(source, self.shader.inputs[key])


def shader_copy(original, assets, profile, layers=None, layer_results=None):
    if layer_results is None:
        layer_results = {}
    material = original.copy()
    try:
        material.name = original.name + " · MKMT"
        graph = Graph(material, f"MKMT · {profile['label']}")
        base, base_alpha = graph.texture(assets["base"], f"{profile['base']} · 基础色 / packed A")
        if layers and layers.overlay:
            base = advanced_shader.optional(
                graph, layer_results, "0x32 参考双色覆盖", base,
                lambda: advanced_shader.overlay_color(graph, base, assets["overlay"], profile["advanced"]["overlay"]))
        base_color = base
        if base_alpha is not None and assets.get("base_packed", False):
            metal = graph.scalar("SUBTRACT", base_alpha, profile["metal_bias"], "Metallic · clamp(A−0.5)", clamp=True)
            graph.plug("Metallic", metal)
            # The source sends this to Tint, whose socket accepts grayscale.
            graph.plug("Specular Tint", base_alpha)
        if "opacity" in assets and assets["opacity"] != 1:
            color, _ = graph.texture(assets["opacity"], f"{profile['opacity']} · 透明度")
            if isinstance(color, tuple):
                graph.plug("Alpha", color[0])
            else:
                # Keep the Blender color-to-float conversion used by the traced input.
                graph.plug("Alpha", color)
        if "normal" in assets:
            color, alpha = graph.texture(assets["normal"], f"{profile['normal']} · Packed normal")
            encoded, rough, y, ao = graph.normal_and_roughness(color, alpha, "主法线", profile)
            ao_color = graph.node("ShaderNodeCombineColor", "AO · 主法线 B", 5)
            for socket in ao_color.inputs[:3]:
                graph.connect(ao, socket)
            base_color = graph.color_mix("MULTIPLY", base, ao_color.outputs[0],
                                         profile["ao_gain"], "AO · 参考默认关闭", 8)
            if "mask" in assets:
                mask, _ = graph.texture(assets["mask"], f"{profile['mask']} · RGB 细节遮罩")
                factors = graph.split(mask, "R/G/B · 细节层 1/2/3")
                for i, factor in enumerate(factors):
                    if f"detail{i}" not in assets:
                        continue
                    detail, detail_alpha = graph.texture(assets[f"detail{i}"], f"{profile['detail'][i]} · 细节层 {i+1}")
                    normal_factor, rough_factor = factor, factor
                    if layers and i in layers.detail:
                        texture = detail.node
                        normal_factor, rough_factor = advanced_shader.optional(
                            graph, layer_results, f"细节层 {i+1} 权重/UV", (factor, factor),
                            lambda: advanced_shader.detail_controls(graph, texture, factor, i+1))
                    layer, layer_rough, _, _ = graph.normal_and_roughness(detail, detail_alpha, f"细节 {i+1}", profile)
                    encoded = graph.color_mix("OVERLAY", encoded, layer, normal_factor, f"法线叠加 {i+1}", 5+i)
                    rough = graph.color_mix("SOFT_LIGHT", rough, layer_rough, rough_factor, f"粗糙度柔光 {i+1}", 5+i)
            graph.plug("Roughness", rough)
            normal = graph.node("ShaderNodeNormalMap", "切线空间法线", 8)
            normal.space = "TANGENT"
            graph.connect(encoded, normal.inputs["Color"])
            out = normal.outputs[0]
            if profile["sharpen_mix"] > 0:
                height = graph.scalar("DIVIDE", graph.scalar("ADD", alpha, y, "A + (1−G)", 5),
                                      y, "细节高度 · (A + 1−G) / (1−G)", 6)
                bump = graph.node("ShaderNodeBump", "参考细节锐化", 8)
                bump.inputs["Strength"].default_value = 0.2
                bump.inputs["Distance"].default_value = 0.1
                graph.connect(height, bump.inputs["Height"])
                graph.connect(out, bump.inputs["Normal"])
                mixer = graph.node("ShaderNodeMix", "混合切线法线与锐化", 9)
                mixer.data_type = "VECTOR"
                graph.connect(profile["sharpen_mix"], mixer.inputs[0])
                graph.connect(out, mixer.inputs[4])
                graph.connect(bump.outputs[0], mixer.inputs[5])
                out = mixer.outputs[1]
            graph.plug("Normal", out)
        graph.plug("Base Color", base_color)

        if "emission" in assets and assets["emission"] != 0:
            light, _ = graph.texture(assets["emission"], f"{profile['emission']} · 发光")
            graph.plug("Emission Color", light)
            if "emission_mask" in assets:
                light_mask, _ = graph.texture(assets["emission_mask"], "发光遮罩")
                mask_factor = light_mask[0] if isinstance(light_mask, tuple) else light_mask
                gain = graph.node("ShaderNodeValue", "发光强度（参考默认 0）", 6)
                gain.outputs[0].default_value = profile["emission_gain"]
                strength = graph.scalar("MULTIPLY", mask_factor, gain.outputs[0], "发光遮罩 × 增益", 8)
                graph.plug("Emission Strength", strength)
        material.use_fake_user = True
        return material
    except Exception:
        bpy.data.materials.remove(material)
        raise


