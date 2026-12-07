# Preparing an add-on release

The installable legacy add-on is the `mk_material_toolkit/` directory. Package it as the sole directory at ZIP root, with `mk_material_toolkit/__init__.py` and its sibling modules and profiles directly inside it. Use the version declared in `bl_info` for the ZIP name and GitHub release.

Compare the package entries against the tracked runtime files. Install, enable, disable and remove the ZIP in a disposable Blender user profile. Record the Blender version and actual coverage. Keep any game files, proprietary references, render outputs and detailed asset paths outside Git. Upload the install ZIP and publish its SHA-256 in the release notes.

To check the SHA-256 after download, use PowerShell `Get-FileHash -Algorithm SHA256 .\MKMT-v0.4.0.zip`, or `shasum -a 256 MKMT-v0.4.0.zip` on a system with `shasum` installed.

Include the full license, copyright and third-party notices inside the add-on directory. Keep the package notices in sync with the repository copies.
