"""Opt-in extensions scoped to confirmed material-layer inputs."""
from dataclasses import dataclass

import bpy

OVERLAY_KEY = "mkmt_layered_overlay_v1"
OVERLAY_TITLE = "复合 · 覆盖色（颜色为美术参数）"


@dataclass(frozen=True)
class Layers:
    overlay: bool = False
    detail: tuple = ()

    @property
    def active(self):
        return self.overlay or bool(self.detail)


def classify(assets, configuration):
    """An actual core pair plus available layer data gates this category."""
    if assets.get("base") is None or isinstance(assets.get("base"), (int, float)) or "normal" not in assets:
        return Layers()
    detail = ()
    if configuration.get("detail_controls") and "mask" in assets:
        detail = tuple(i for i in range(3) if (image := assets.get(f"detail{i}")) is not None
                       and not isinstance(image, (int, float)) and max(image.size) > 1)
    return Layers(configuration.get("overlay") is not None and "overlay" in assets, detail)


def optional(graph, results, feature, default, build):
    """Remove only new nodes if an optional branch cannot be compiled."""
    checkpoint = set(graph.tree.nodes)
    try:
        output = build()
    except Exception as error:
        for node in list(graph.tree.nodes):
            if node not in checkpoint:
                graph.tree.nodes.remove(node)
        results[feature] = f"{type(error).__name__}: {error}"
        return default
    results[feature] = ""
    return output


def overlay_group():
    known = next((group for group in bpy.data.node_groups if group.get(OVERLAY_KEY)), None)
    if known:
        return known
    tree = bpy.data.node_groups.new("MKMT · 复合覆盖色", "ShaderNodeTree")
    try:
        tree[OVERLAY_KEY] = True
        white = (1.0, 1.0, 1.0, 1.0)
        for name, type_, default in (("基础色", "NodeSocketColor", white),
                                     ("覆盖选择遮罩", "NodeSocketFloat", 0.0),
                                     ("染色 A", "NodeSocketColor", white),
                                     ("染色 B", "NodeSocketColor", white),
                                     ("覆盖强度", "NodeSocketFloat", 0.0)):
            socket = tree.interface.new_socket(name=name, in_out="INPUT", socket_type=type_)
            socket.default_value = default
            if type_ == "NodeSocketFloat":
                socket.min_value, socket.max_value = 0.0, 1.0
        tree.interface.new_socket(name="颜色", in_out="OUTPUT", socket_type="NodeSocketColor")
        source = tree.nodes.new("NodeGroupInput")
        target = tree.nodes.new("NodeGroupOutput")
        source.location, target.location = (-480, 0), (440, 0)

        def mix(label, mode, x, factor, a, b):
            node = tree.nodes.new("ShaderNodeMixRGB")
            node.label, node.blend_type, node.location = label, mode, (x, 0)
            for value, input_ in zip((factor, a, b), node.inputs):
                if isinstance(value, float):
                    input_.default_value = value
                else:
                    tree.links.new(value, input_)
            return node.outputs[0]

        s = source.outputs
        tint = mix("参考：遮罩选择双色", "MIX", -260, s["覆盖选择遮罩"], s["染色 A"], s["染色 B"])
        dyed = mix("参考：与基础色相乘", "MULTIPLY", -45, 1.0, s["基础色"], tint)
        selected = mix("中性起点：保持基础色", "MIX", 170, s["覆盖强度"], s["基础色"], dyed)
        tree.links.new(selected, target.inputs["颜色"])
        return tree
    except Exception:
        bpy.data.node_groups.remove(tree)
        raise


def overlay_color(graph, base, mask, semantic):
    if isinstance(mask, (int, float)):
        signal = mask
    else:
        signal, _ = graph.texture(mask, f"{semantic} · 覆盖色选择")
    node = graph.node("ShaderNodeGroup", OVERLAY_TITLE, 5)
    node.node_tree = overlay_group()
    graph.connect(base, node.inputs["基础色"])
    graph.connect(signal, node.inputs["覆盖选择遮罩"])
    return node.outputs["颜色"]


def detail_controls(graph, texture, factor, layer):
    """Separate editable gains from the traced detail graph. Defaults are neutral."""
    controls = graph.node("ShaderNodeTexCoord", f"层 {layer} · 活动 UV", 0)
    scale = graph.node("ShaderNodeVectorMath", f"层 {layer} · UV 缩放（美术）", 1)
    scale.operation = "SCALE"
    scale.inputs["Scale"].default_value = 1.0
    graph.connect(controls.outputs["UV"], scale.inputs[0])
    normal = graph.scalar("MULTIPLY", factor, 1.0, f"层 {layer} · 法线权重", 4, clamp=True)
    rough = graph.scalar("MULTIPLY", factor, 1.0, f"层 {layer} · 粗糙度权重", 4, clamp=True)
    graph.connect(scale.outputs[0], texture.inputs["Vector"])
    return normal, rough


