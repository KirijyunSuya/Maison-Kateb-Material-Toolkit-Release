"""Build native Blender node graphs without changing source materials."""
import os
import bpy

from .channels import CONSTANTS, load_native

ROLES = (
    ("Base Color", "基础颜色", ""), ("Metallic", "金属度", ""),
    ("Roughness", "粗糙度", ""), ("Glossiness", "光泽度", "反相接粗糙度"),
    ("Normal", "法线", ""), ("AO", "环境光遮蔽", "乘到基础颜色"),
    ("Specular", "镜面反射", "连接 IOR Level"),
    ("Alpha", "不透明度", ""), ("Emission Color", "自发光", ""),
    ("Detail Mask", "细节遮罩", "保留为独立节点"),
    ("Custom Mask", "自定义遮罩", "保留为独立节点，可重复"),
)


def effective_role(role):
    return "Roughness" if role == "Glossiness" else role


def material_assets(bindings, image_cache):
    used = set()
    images = []
    for binding in bindings:
        source, role, channel, normal_mode, flip_green = binding
        key = effective_role(role)
        if key in used and key != "Custom Mask":
            raise ValueError("重复用途: " + key)
        used.add(key)
        if role == "Normal" and (channel != "RGB" or source in CONSTANTS):
            raise ValueError("法线需要一张纹理，通道选 RGB，再指定编码")
        if source in CONSTANTS:
            images.append(None)
            continue
        space = "sRGB" if channel == "RGB" and role in {"Base Color", "Emission Color"} else "Non-Color"
        cache_key = (os.path.normcase(os.path.abspath(source)), space)
        if cache_key not in image_cache:
            image_cache[cache_key] = load_native(source, space)
        images.append(image_cache[cache_key])
    return images


def build_copy(original, bindings, image_cache):
    if not bindings:
        raise ValueError("没有配置贴图用途")
    images = material_assets(bindings, image_cache)
    material = original.copy()
    try:
        material.name = original.name + " · MKMT"
        if material.node_tree is None:
            material.use_nodes = True
        tree = material.node_tree
        old_nodes = list(tree.nodes)
        previous_output = next((node for node in old_nodes
                                if node.type == "OUTPUT_MATERIAL" and node.is_active_output), None)
        anchor = max((getattr(node, "location_absolute", node.location).x + node.width
                      for node in old_nodes), default=0) + 170
        frame = tree.nodes.new("NodeFrame")
        frame.label = "Maison Kateb Material Toolkit"
        frame.location = (anchor, 0)

        def node(kind, x, y, label=""):
            item = tree.nodes.new(kind)
            item.parent = frame
            item.location = (x, y)
            item.label = label
            return item

        def wire(source_socket, target_socket):
            tree.links.new(source_socket, target_socket)

        def math(operation, first, second, x, y):
            item = node("ShaderNodeMath", x, y)
            item.operation = operation
            for value, target in zip((first, second), item.inputs):
                if isinstance(value, (int, float)):
                    target.default_value = value
                else:
                    wire(value, target)
            return item.outputs[0]

        shader = node("ShaderNodeBsdfPrincipled", 1550, 0)
        output = node("ShaderNodeOutputMaterial", 1890, 0)
        output.is_active_output = True
        wire(shader.outputs["BSDF"], output.inputs["Surface"])
        if previous_output is not None:
            for socket in ("Volume", "Displacement"):
                previous = previous_output.inputs[socket]
                if previous.is_linked:
                    wire(previous.links[0].from_socket, output.inputs[socket])
        signals = {}
        for i, (binding, image) in enumerate(zip(bindings, images)):
            source, role, channel, encoding, flip = binding
            y = -350 * i
            if image is None:
                value = CONSTANTS[source]
                texture = node("ShaderNodeRGB", 0, y, f"{role} · {source}")
                texture.outputs[0].default_value = (value, value, value, 1)
                signal = texture.outputs[0]
                if channel != "RGB":
                    scalar = node("ShaderNodeValue", 220, y, channel)
                    scalar.outputs[0].default_value = 1 if channel == "A" else value
                    signal = scalar.outputs[0]
            else:
                texture = node("ShaderNodeTexImage", 0, y, f"{role} · {channel}")
                texture.image = image
                signal = texture.outputs["Color"]
                if channel == "A":
                    signal = texture.outputs["Alpha"]
                elif channel != "RGB" or (role == "Normal" and (flip or encoding != "RGB")):
                    separate = node("ShaderNodeSeparateColor", 240, y)
                    wire(signal, separate.inputs[0])
                    red, green, blue = (separate.outputs[k] for k in ("Red", "Green", "Blue"))
                    if channel != "RGB":
                        signal = {"R": red, "G": green, "B": blue}[channel]
                    else:
                        if encoding == "RG":
                            # Positive tangent Z from two explicitly selected UNORM channels.
                            x = math("MULTIPLY", math("SUBTRACT", red, 0.5, 420, y), 2, 600, y)
                            dy = math("MULTIPLY", math("SUBTRACT", green, 0.5, 420, y-180), 2, 600, y-180)
                            xx = math("MULTIPLY", x, x, 780, y)
                            yy = math("MULTIPLY", dy, dy, 780, y-180)
                            radicand = math("SUBTRACT", 1, math("ADD", xx, yy, 960, y), 1140, y)
                            positive = math("MAXIMUM", radicand, 0, 1320, y)
                            root = math("SQRT", positive, 0, 1320, y-180)
                            blue = math("ADD", math("MULTIPLY", root, 0.5, 1500, y-250), 0.5, 1680, y-250)
                        if flip:
                            green = math("SUBTRACT", 1, green, 420, y-280)
                        combine = node("ShaderNodeCombineColor", 1880 if encoding == "RG" else 620, y)
                        for value, name in zip((red, green, blue), ("Red", "Green", "Blue")):
                            wire(value, combine.inputs[name])
                        signal = combine.outputs[0]
            if role == "Glossiness":
                signal = math("SUBTRACT", 1, signal, 1040, y)
            if role == "Normal":
                normal = node("ShaderNodeNormalMap", 2060 if encoding == "RG" else 900, y)
                wire(signal, normal.inputs["Color"])
                signal = normal.outputs["Normal"]
            if role in {"Detail Mask", "Custom Mask"}:
                mask = node("NodeReroute", 1050, y, role)
                wire(signal, mask.inputs[0])
                continue
            signals[effective_role(role)] = signal

        if "AO" in signals:
            multiply = node("ShaderNodeMixRGB", 1220, 150, "Base Color × AO")
            multiply.blend_type = "MULTIPLY"
            multiply.inputs[0].default_value = 1
            multiply.inputs[1].default_value = shader.inputs["Base Color"].default_value
            if "Base Color" in signals:
                wire(signals["Base Color"], multiply.inputs[1])
            wire(signals.pop("AO"), multiply.inputs[2])
            signals["Base Color"] = multiply.outputs[0]
        for role, signal in signals.items():
            wire(signal, shader.inputs["Specular IOR Level" if role == "Specular" else role])
        if "Emission Color" in signals:
            shader.inputs["Emission Strength"].default_value = 1
        if any(binding[3] == "RG" and binding[1] == "Normal" for binding in bindings):
            shader.location.x = 2280
            output.location.x = 2600
        material.use_fake_user = True
        return material
    except Exception:
        bpy.data.materials.remove(material)
        raise


def release_unused(images):
    for image in images.values():
        if image.users == 0:
            bpy.data.images.remove(image)



