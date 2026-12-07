# Maison Kateb Material Toolkit

[简体中文](README.zh-CN.md) · [Downloads](https://github.com/KirijyunSuya/Maison-Kateb-Material-Toolkit-Release/releases) · [Report an issue](https://github.com/KirijyunSuya/Maison-Kateb-Material-Toolkit-Release/issues)

MKMT is a Blender add-on that builds Call of Duty character and equipment materials from assets you already have locally. It scans material TXT files and texture folders recursively, matches material slots on selected meshes, and builds editable shader nodes on material copies. The original assignments can be restored. MKMT runs offline.

## Install

- The add-on metadata declares Blender **4.5 or later**. This release was tested on **Blender 5.2.0 LTS for Windows**.
- Download **MKMT-v0.4.0.zip** from [Releases](https://github.com/KirijyunSuya/Maison-Kateb-Material-Toolkit-Release/releases). Use the attached add-on ZIP.
- If updating, disable the old copy under **Edit → Preferences → Add-ons**. Choose **Install from Disk** from the menu, select the ZIP as downloaded, and enable **Maison Kateb Material Toolkit**. Save your work and restart Blender if the old panel remains visible.

## Restore materials

1. Import one character using your preferred importer. Select the meshes you want to process.
2. In the 3D Viewport, press **N** and open **MK Material**. Set the asset directory containing the material TXT and textures. You may set an additional texture directory.
3. Leave the game on **自动识别** (Auto Detect). Choose **基础还原 · Standard** or **高级还原 · Advanced** under **材质还原精度** (Reconstruction Mode), directly below the game selector, and click **一键还原材质** (Restore Materials).
4. Review the report. Use **恢复原材质** (Restore Original Materials) to restore assignments, including before rebuilding with a different mode.

**Standard** is the default. It builds the confirmed color, normal and PBR inputs and supported transparency and detail layers for each profile. **Advanced** adds editable controls to eligible MWIII materials. These include two-color overlays and separate UV, normal and roughness controls for applicable detail layers. The overlay starts at zero strength. Adjust the controls in the generated material in Blender’s Shader Editor. Where a layer is unavailable, Advanced keeps the Standard path.

## Game support

| Game | Scope in v0.4.0 |
| --- | --- |
| Black Ops 6 (BO6) | Studied and tested automated application on the Westpoint Medic body and head. |
| Black Ops 7 (BO7) | Studied and tested automated application on Wei Lin. The tested materials use the core PBR inputs and report partial restoration. |
| Modern Warfare III (MWIII) | Automated application on the confirmed König body and head layouts. Advanced overlays and detail controls apply to eligible layers. Unresolved packed channels and specialized materials can still produce basic or partial results. |
| Modern Warfare (2019) | Manually selectable reference profile. Tested with a synthetic FBX case. |
| Black Ops Cold War (BOCW), Vanguard (VG), Modern Warfare II (MWII), and MW4 | Available identification evidence varies by game. Automatic material application remains disabled for these games. |

Automatic identification is intended for one character and its related assets at a time. Process character sets drawn from different games separately. Identification is a separate result from shader support.

## Limits and common questions

- **What does “complete” mean in the report?** It covers the confirmed inputs for the selected profile. Basic and partial results are expected when some channels or layers are unresolved. MKMT reports missing textures, conflicts and unknown semantics.
- **Does MKMT recreate game shaders exactly?** Special-purpose skin, hair, eye and lens reconstruction and original in-game dye parameters are outside the verified scope. Advanced dye controls are for Blender editing.
- **What model and texture formats can I use?** The add-on processes imported meshes with UVs and material slots. GLB/GLTF, FBX and CAST have been exercised with various profiles. Blender loads the textures natively. Test samples included DDS, PNG, TIFF and TIF. DDS results depend on compression and available channels. For example, the tested BC4 and BC1 data do not supply an independent packed alpha channel.
- **Why is a CAST mesh dark in Cycles?** For the affected imported normals, open **高级工具** (Advanced Tools) and use **添加 Cycles 法线兼容** (Add Cycles Normal Compatibility). This optional modifier has its own removal control.
- **How do I report a problem?** Include the Blender and MKMT versions, game, mode, model import format, render engine and a short reproduction. Copy only the relevant report lines, with file paths and private details removed. Use [Issues](https://github.com/KirijyunSuya/Maison-Kateb-Material-Toolkit-Release/issues).

## Attribution

Maison Kateb Material Toolkit is an independent third-party project. It is unaffiliated with Activision, the game developers and the Blender Foundation. Game names and assets belong to their respective rights holders. The project distributes the add-on source and has no claim to redistribute original game assets. See [third-party notices](THIRD_PARTY_NOTICES.md) and the [changelog](CHANGELOG.md).

## License

MKMT’s own source code is licensed under **GNU GPL v3.0 or later** (`GPL-3.0-or-later`). The Blender add-on ZIP includes the full license, copyright notice, and third-party notices. See [LICENSE](LICENSE) and [COPYRIGHT.md](COPYRIGHT.md).
