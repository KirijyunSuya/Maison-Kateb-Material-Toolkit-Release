"""Registry; numeric enum values preserve existing Blender scene choices."""
import json
from pathlib import Path

DEFINITIONS = (
    ("MW2019", "mw2019", "Modern Warfare 2019", 3),
    ("BOCW", "bocw", "Black Ops Cold War", 4),
    ("VANGUARD", "vanguard", "Vanguard", 5),
    ("MWII", "mwii", "Modern Warfare II", 1),
    ("MWIII", "mwiii", "Modern Warfare III", 2),
    ("BO6", "bo6", "Black Ops 6", 0),
    ("BO7", "bo7", "Black Ops 7", 6),
    ("MW4", "mw4", "Modern Warfare 4", 7),
)
LABELS = {key: label for key, _, label, _ in DEFINITIONS}
PROFILES = {key: json.loads(Path(__file__).with_name(f"profile_{file}.json").read_text(encoding="utf-8-sig"))
            for key, file, _, _ in DEFINITIONS}
GAME_ITEMS = [("AUTO", "自动识别（COD16–23）", "按所选人物的实际材质记录及本地资产证据识别", 8)]
GAME_ITEMS.extend((key, PROFILES[key]["label"], PROFILES[key]["state"], number)
                  for key, _, _, number in DEFINITIONS)

# Paired layout plus companion semantics traced to the corresponding person loaders.
# Reference-only options remain manual until real asset coverage is available.
LAYOUTS = {"BO6": {"0x55", "0x59"}, "BO7": {"0x49", "0x4d"},
           "MWIII": {"0xc", "0x26"}, "MW2019": {"0x1b", "0x7b"}}
AUTO_VERIFIED = frozenset(("BO6", "BO7", "MWIII"))

