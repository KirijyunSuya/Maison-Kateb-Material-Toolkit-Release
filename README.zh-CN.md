# Maison Kateb Material Toolkit

[English](README.md) · [下载](https://github.com/KirijyunSuya/Maison-Kateb-Material-Toolkit-Release/releases) · [反馈问题](https://github.com/KirijyunSuya/Maison-Kateb-Material-Toolkit-Release/issues)

MKMT 是 Blender 插件，可使用你本地已有的资产为《使命召唤》人物和装备构建材质。它递归扫描材质 TXT 和贴图目录，匹配选中网格的材质槽，并在材质副本上建立可编辑的着色器节点。原材质分配可以恢复。MKMT 在本地离线运行。

## 安装

- 插件元数据声明支持 **Blender 4.5 或更高版本**。本版在 **Windows 版 Blender 5.2.0 LTS** 上完成测试。
- 从 [Releases](https://github.com/KirijyunSuya/Maison-Kateb-Material-Toolkit-Release/releases) 下载随发行附带的插件包 **MKMT-v0.4.0.zip**。
- 升级时先在「编辑 → 偏好设置 → 插件」里停用旧版。通过页面菜单选择「从磁盘安装」，直接选择下载的 ZIP 并启用 **Maison Kateb Material Toolkit**。如果界面仍显示旧版，保存工作后重启 Blender。

## 一键还原材质

1. 使用任意导入器导入一个人物，选中要处理的网格。
2. 在 3D 视图按 **N** 打开 **MK Material**。设置包含材质 TXT 和贴图的资产目录，也可以指定附加贴图库。
3. 游戏版本保留「**自动识别**」。在游戏版本下方的「**材质还原精度**」中选「**基础还原 · Standard**」或「**高级还原 · Advanced**」，点击「**一键还原材质**」。
4. 查看处理报告。点击「**恢复原材质**」即可恢复原材质分配，也可以在切换模式、重新生成前先恢复。

**Standard** 为默认模式，按各配置构建已确认的颜色、法线和 PBR 输入以及适用的透明和细节层。**Advanced** 为符合条件的 MWIII 材质添加可编辑控件，包括双色覆盖，以及适用细节层的独立 UV、法线和粗糙度控件。覆盖强度初始为零。在 Blender 着色器编辑器中调整生成材质的控件。缺少适用图层时，Advanced 保留 Standard 的处理结果。

## 游戏支持范围

| 游戏 | v0.4.0 的验证范围 |
| --- | --- |
| Black Ops 6（BO6） | 已在 Westpoint Medic 身体及头部测试自动应用。 |
| Black Ops 7（BO7） | 已在 Wei Lin 上测试自动应用。实测材质接入核心 PBR 输入，报告为部分还原。 |
| Modern Warfare III（MWIII） | 已在确认的 König 身体及头部布局测试自动应用。Advanced 的覆盖及细节控件仅用于符合条件的图层。未知打包通道和专用材质仍可能得到基础或部分还原结果。 |
| Modern Warfare（2019） | 可手动选择参考配置，已通过合成 FBX 案例测试。 |
| Black Ops Cold War（BOCW）、Vanguard（VG）、Modern Warfare II（MWII）和 MW4 | 识别证据因游戏而异，这几个游戏的自动材质应用保持禁用。 |

自动识别以一个人物及其关联资产为单位。来自不同游戏的人物套件请分开处理。报告单独列出游戏识别和材质支持情况。

## 限制与常见问题

- **报告中的「完整」是什么意思？** 表示覆盖当前配置中已确认的输入。通道或图层仍有待确认时，会出现基础或部分还原结果。报告会标出缺失贴图、冲突和未知语义。
- **能否完全复刻游戏材质？** 专用皮肤、头发、眼睛、镜片和原版游戏染色参数尚未通过验证。Advanced 的染色控件用于 Blender 内编辑。
- **支持哪些模型和贴图格式？** 插件处理已导入且具备 UV 和材质槽的网格，GLB/GLTF、FBX 和 CAST 已在不同配置中测试。贴图由 Blender 原生加载。测试样本覆盖 DDS、PNG、TIFF 和 TIF。DDS 的结果取决于压缩格式和可用通道，例如实测的 BC4 和 BC1 数据均未提供可独立使用的打包 Alpha。
- **为什么 CAST 网格在 Cycles 发黑？** 对受导入法线影响的网格，可展开「高级工具」，点击「添加 Cycles 法线兼容」。此修改器按需使用，可通过独立按钮移除。
- **如何反馈问题？** 请附上 Blender 和 MKMT 版本、游戏、还原模式、模型导入格式、渲染引擎及简短复现步骤。只复制相关报告行，并先去掉文件路径及私人信息。通过 [Issues](https://github.com/KirijyunSuya/Maison-Kateb-Material-Toolkit-Release/issues) 提交。

## 归属

Maison Kateb Material Toolkit 是独立第三方项目，与 Activision、相关游戏开发商及 Blender Foundation 无官方隶属关系。游戏名称和资产归各自权利人所有。项目发行内容为插件源码，项目不主张任何原始游戏资产再分发权。见[第三方说明](THIRD_PARTY_NOTICES.md)和[变更记录](CHANGELOG.md)。

## 许可证

MKMT 自有源码采用 **GNU GPL 第 3 版或任何后续版本**（`GPL-3.0-or-later`）。Blender 安装 ZIP 附有许可证全文、版权声明及第三方说明。见 [LICENSE](LICENSE) 和 [COPYRIGHT.md](COPYRIGHT.md)。
