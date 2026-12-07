"""Build or query an offline index of already published asset IDs."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
import hashlib
from pathlib import Path
import re
import sqlite3
import struct

SCHEMA_VERSION = 1
GAMES = ("MW2019", "BOCW", "VANGUARD", "MWII", "MWIII", "BO6", "BO7", "MW4")
TAGS = {"BLKOPSCW": "BOCW", "MODWAR22": "MWII", "YAMYAMOK": "MWIII",
        "BLACKOP6": "BO6", "BLACKOP7": "BO7", "MODWAR7": "MW4"}
SNAPSHOTS = ("blkopscw", "modwar22", "yamyamok", "blackop6", "blackop7", "modwar7")
KINDS = {"material": "material", "xmaterial": "material", "image": "image", "ximage": "image",
         "model": "model", "xmodel": "model"}
MASK = (1 << 63) - 1
WRAP = (1 << 64) - 1
OFFSETS = {"treyarch": 0xCBF29CE484222325, "iw": 0x47F5817A5EF961BA}
RECORD = struct.Struct("<QH")
POOL_LINE = re.compile(r"^\s*(\d+)\s+([A-Za-z0-9_]+)\s+([\d,]+)\s*$")


def asset_hash(value):
    if isinstance(value, str):
        value = value.strip().lower().removeprefix("0x")
        if not re.fullmatch(r"[0-9a-f]{1,16}", value):
            raise ValueError(f"无效十六进制哈希: {value!r}")
        value = int(value, 16)
    if not 0 <= value <= WRAP:
        raise ValueError("哈希超出 64 位")
    return value & MASK


def name_hash(name, family):
    h = OFFSETS[family]
    for byte in name.strip().lower().replace("\\", "/").encode("utf8"):
        h = ((h ^ byte) * 0x100000001B3) & WRAP
    return h & MASK


def sha256(path):
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def prepare(connection):
    old = connection.execute("PRAGMA user_version").fetchone()[0]
    if old not in (0, SCHEMA_VERSION):
        raise ValueError(f"不支持的索引版本: {old}")
    if old == 0 and connection.execute("SELECT name FROM sqlite_master LIMIT 1").fetchone():
        raise ValueError("目标已有其他 SQLite 数据，请指定新的索引文件")
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS sources (
            id INTEGER PRIMARY KEY, game TEXT NOT NULL, provider TEXT NOT NULL,
            revision TEXT NOT NULL, digest TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            UNIQUE(game, provider, revision, digest)
        );
        CREATE TABLE IF NOT EXISTS membership (
            kind TEXT NOT NULL, hash INTEGER NOT NULL, source INTEGER NOT NULL REFERENCES sources(id),
            PRIMARY KEY(kind, hash, source)
        ) WITHOUT ROWID;
        CREATE TABLE IF NOT EXISTS names (
            kind TEXT NOT NULL, hash INTEGER NOT NULL, family TEXT NOT NULL,
            name TEXT NOT NULL, provider TEXT NOT NULL, revision TEXT NOT NULL,
            PRIMARY KEY(kind, hash, family, name, provider, revision)
        ) WITHOUT ROWID;
    """)
    connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def read_map(path):
    result = {}
    with Path(path).open(encoding="utf-8-sig") as handle:
        for text in handle:
            match = POOL_LINE.fullmatch(text.rstrip())
            if match:
                number, label, count = match.groups()
                index = int(number)
                if index in result:
                    raise ValueError(f"{path}: 重复 pool {index}")
                result[index] = (label.lower(), int(count.replace(",", "")))
    if not any(label in KINDS for label, _ in result.values()):
        raise ValueError(f"{path}: 没有识别到材质、图像或模型池")
    return result


def read_header(file):
    prefix = file.read(10)
    if len(prefix) != 10 or not prefix.startswith(b"CODIDS"):
        raise ValueError("无效 CODIDS 文件头")
    version, tag_size = struct.unpack("<HH", prefix[6:])
    if version != 1 or not 0 < tag_size <= 64:
        raise ValueError(f"不支持 CODIDS 版本或标识长度: {version}/{tag_size}")
    fields = file.read(tag_size + 8)
    if len(fields) != tag_size + 8:
        raise ValueError("CODIDS 文件头被截断")
    tag = fields[:tag_size].decode("ascii")
    if tag not in TAGS:
        raise ValueError(f"未支持的快照标签: {tag}")
    count = struct.unpack("<Q", fields[tag_size:])[0]
    return tag, count


def activate(connection, game, provider, version, fingerprint):
    existing = connection.execute(
        "SELECT id FROM sources WHERE game=? AND provider=? AND revision=? AND digest=?",
        (game, provider, version, fingerprint)).fetchone()
    connection.execute("UPDATE sources SET active=0 WHERE game=? AND provider=?", (game, provider))
    if existing:
        connection.execute("UPDATE sources SET active=1 WHERE id=?", existing)
        return existing[0], False
    row = connection.execute(
        "INSERT INTO sources(game,provider,revision,digest) VALUES(?,?,?,?)",
        (game, provider, version, fingerprint))
    return row.lastrowid, True


def import_snapshot(connection, path, revision=""):
    path = Path(path)
    map_path = path.with_suffix(".pools.txt")
    pools = read_map(map_path)
    relative_provider = "hash-slinging-slasher/CODIDS"
    fingerprint = sha256(path) + ":" + sha256(map_path)
    with path.open("rb") as handle, connection:
        tag, total = read_header(handle)
        if path.stat().st_size != handle.tell() + RECORD.size * total:
            raise ValueError(f"{path.name}: 文件长度与记录数不符")
        source, needs_import = activate(connection, TAGS[tag], relative_provider, revision or fingerprint, fingerprint)
        if not needs_import:
            return TAGS[tag], 0
        observed = Counter()
        accepted = 0
        remaining = total
        target = {index: KINDS[label] for index, (label, _) in pools.items() if label in KINDS}
        while remaining:
            count = min(remaining, 32768)
            data = handle.read(count * RECORD.size)
            if len(data) != count * RECORD.size:
                raise ValueError("快照导入期间文件长度改变")
            batch = []
            for raw, pool in RECORD.iter_unpack(data):
                kind = target.get(pool)
                if kind is not None:
                    observed[pool] += 1
                    if raw:
                        batch.append((kind, asset_hash(raw), source))
            connection.executemany("INSERT OR IGNORE INTO membership VALUES (?,?,?)", batch)
            accepted += len(batch)
            remaining -= count
        for index, (label, declared) in pools.items():
            if label in KINDS and observed[index] != declared:
                raise ValueError(f"{path.name}: pool {index} ({label}) 记录数与映射不符")
        if not accepted:
            raise ValueError("快照没有可导入的记录")
        return TAGS[tag], accepted


def import_membership_csv(connection, path, revision=""):
    """An explicit game column is required; shared name tables cannot vote."""
    fingerprint = sha256(path)
    source_ids = {}
    batch = []
    with Path(path).open(encoding="utf-8-sig", newline="") as handle, connection:
        rows = csv.DictReader(handle)
        if not {"game", "kind", "hash"} <= set(rows.fieldnames or ()):
            raise ValueError("带游戏归属的 CSV 需要 game,kind,hash 表头")
        for row in rows:
            game = row["game"].strip().upper()
            kind = KINDS.get(row["kind"].strip().lower())
            if game not in GAMES or kind is None:
                raise ValueError(f"第 {rows.line_num} 行游戏或资产类型无效")
            provider = row.get("source", "").strip() or f"local/{Path(path).name}"
            version = row.get("version", "").strip() or revision or fingerprint
            key = game, provider, version
            if key not in source_ids:
                if any(previous[:2] == key[:2] for previous in source_ids):
                    raise ValueError("同一 CSV 中同一来源只能有一个活动版本")
                source_ids[key] = activate(connection, game, provider, version, fingerprint)[0]
            value = asset_hash(row["hash"])
            if value:
                batch.append((kind, value, source_ids[key]))
            name = row.get("name", "").strip()
            if value and name:
                family = "treyarch" if game == "BOCW" else "iw" if game in {"MWII", "MWIII", "BO6", "BO7", "MW4"} else "local"
                connection.execute("INSERT OR IGNORE INTO names VALUES (?,?,?,?,?,?)",
                                   (kind, value, family, name, provider, version))
            if len(batch) >= 8192:
                connection.executemany("INSERT OR IGNORE INTO membership VALUES (?,?,?)", batch)
                batch.clear()
        connection.executemany("INSERT OR IGNORE INTO membership VALUES (?,?,?)", batch)


def import_names(connection, directory, revision=""):
    count = 0
    for names, kind in (("xmaterials", "material"), ("ximages", "image"), ("xmodels", "model")):
        for family, suffix in (("treyarch", ""), ("iw", "_v2")):
            path = Path(directory) / f"fnv1a_{names}{suffix}.csv"
            if not path.is_file():
                continue
            version = revision or sha256(path)
            batch = []
            with path.open(encoding="utf-8-sig", newline="") as handle, connection:
                for row in csv.reader(handle):
                    if not row or row[0].lower() in {"hash", "key"}:
                        continue
                    if len(row) < 2:
                        continue
                    key = asset_hash(row[0])
                    label = ",".join(row[1:]).strip()
                    if label:
                        batch.append((kind, key, family, label, f"cod-name-db/{path.name}", version))
                    if len(batch) >= 8192:
                        connection.executemany("INSERT OR IGNORE INTO names VALUES (?,?,?,?,?,?)", batch)
                        count += len(batch)
                        batch.clear()
                connection.executemany("INSERT OR IGNORE INTO names VALUES (?,?,?,?,?,?)", batch)
                count += len(batch)
    return count


class LocalIndex:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def lookup(self, evidence):
        """Return typed keys with all active game memberships and provenance."""
        results = defaultdict(dict)
        query = """SELECT m.hash,s.game,s.provider,s.revision
                   FROM membership m JOIN sources s ON m.source=s.id
                   WHERE m.kind=? AND m.hash IN ({}) AND s.active=1"""
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=1.0)) as connection:
            if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
                raise ValueError("本地索引不是支持的 MKMT SQLite 版本")
            for kind, values in evidence.items():
                keys = sorted(set(values))
                for i in range(0, len(keys), 400):
                    chunk = keys[i:i+400]
                    placeholders = ",".join("?" for _ in chunk)
                    for digest, game, provider, revision in connection.execute(query.format(placeholders), (kind, *chunk)):
                        results[(kind, digest)].setdefault(game, set()).add((provider, revision))
        return results

    def names(self, kind, key):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=1.0)) as connection:
            return connection.execute(
                "SELECT DISTINCT name,family,provider,revision FROM names WHERE kind=? AND hash=? LIMIT 30",
                (kind, asset_hash(key))).fetchall()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--snapshot-dir", type=Path)
    parser.add_argument("--snapshot", type=Path, action="append", default=[])
    parser.add_argument("--names-dir", type=Path)
    parser.add_argument("--csv", type=Path, action="append", default=[])
    parser.add_argument("--revision", default="")
    parser.add_argument("--names-revision", default="")
    args = parser.parse_args()
    snapshots = list(args.snapshot)
    if args.snapshot_dir:
        snapshots.extend(path for stem in SNAPSHOTS if
                         (path := args.snapshot_dir / f"{stem}.ids").is_file())
    if not (snapshots or args.csv or args.names_dir):
        parser.error("Specify local snapshots, a membership CSV or a names directory")
    sources = [*snapshots, *args.csv]
    if args.database.resolve() in {item.resolve() for item in sources}:
        parser.error("The output database cannot be an input file")
    with closing(sqlite3.connect(args.database)) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        prepare(connection)
        for path in dict.fromkeys(snapshots):
            game, count = import_snapshot(connection, path, args.revision)
            print(f"{game}: {count:,} typed rows imported (0 = already indexed)")
        for path in args.csv:
            import_membership_csv(connection, path, args.revision)
        if args.names_dir:
            print(f"{import_names(connection, args.names_dir, args.names_revision):,} name rows")
        print("Index:", args.database.resolve())


if __name__ == "__main__":
    main()

