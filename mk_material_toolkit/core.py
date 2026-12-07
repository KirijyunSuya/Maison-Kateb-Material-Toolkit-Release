import os, csv, re
from collections import defaultdict

EXTENSIONS = ('.png', '.tif', '.tiff', '.dds', '.tga', '.jpg', '.jpeg', '.exr')

def normalize(name):
    name = os.path.basename(name).casefold()
    name = re.sub(r'\.txt$', '', name)
    name = re.sub(r'\.\d{3}$', '', name)
    name = re.sub(r'_images$', '', name)
    return re.sub(r'^m_', '', name)

def semantic(value):
    value = value.strip().casefold()
    m = re.fullmatch(r'unk_semantic_(?:0x)?([0-9a-f]+)', value)
    return ('0x%x' % int(m.group(1),16)) if m else value

def parse(path):
    rows, issues = [], []
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        for n, row in enumerate(reader, 1):
            if not row or all(not x.strip() for x in row): continue
            if n == 1 and len(row) >= 2 and row[0].strip().casefold() == 'semantic': continue
            if len(row) != 2 or not all(x.strip() for x in row):
                issues.append('行 %d 无效: %s' % (n, row)); continue
            raw, image = (x.strip() for x in row)
            key = semantic(raw)
            if any(x['semantic'] == key for x in rows): issues.append('行 %d 语义重复: %s' % (n, raw))
            if not re.fullmatch(r'0x[0-9a-f]+', key): issues.append('行 %d 未知语义: %s' % (n, raw))
            rows.append(dict(raw=raw, semantic=key, image=image))
    return rows, issues

def scan(roots):
    txt, images, errors = [], defaultdict(list), []
    def onerror(e): errors.append(str(e))
    for root in roots:
        if not os.path.isdir(root): errors.append('目录不存在: '+root); continue
        for base, dirs, files in os.walk(root, onerror=onerror, followlinks=False):
            for name in files:
                path = os.path.join(base,name); stem, ext = os.path.splitext(name)
                if ext.casefold() == '.txt': txt.append(path)
                elif ext.casefold() in EXTENSIONS: images[stem.casefold()].append(path)
    return sorted(set(txt)), {k:sorted(set(v)) for k,v in images.items()}, errors

def match(name, paths):
    exact = [p for p in paths if os.path.splitext(os.path.basename(p))[0].casefold() == name.casefold()]
    if exact: return exact
    norm = [p for p in paths if normalize(p) == normalize(name)]
    if norm: return norm
    hashes = re.findall(r'xmaterial_[0-9a-f]+', name.casefold())
    return [p for p in paths if hashes and hashes[0] in os.path.basename(p).casefold()]

def resolve(name, images):
    if name.startswith('$'): return []
    stem, ext = os.path.splitext(os.path.basename(name))
    if ext.casefold() not in EXTENSIONS: stem, ext = os.path.basename(name), ''
    paths = images.get(stem.casefold(), [])
    return [p for p in paths if not ext or os.path.splitext(p)[1].casefold() == ext.casefold()]
