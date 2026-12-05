"""Minimal s-expression reader/writer and KiCad symbol-library helpers."""
import os
import re

KICAD_SYM_DIR = os.environ.get(
    "KICAD_SYMBOL_DIR", r"C:\Program Files\KiCad\10.0\share\kicad\symbols")


class Sym(str):
    """Bare (unquoted) atom."""


_tok = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))', re.S)


def parse(text):
    pos = 0
    stack = [[]]
    n = len(text)
    while pos < n:
        m = _tok.match(text, pos)
        if not m:
            if text[pos:].strip() == "":
                break
            raise ValueError("parse error at %d" % pos)
        pos = m.end()
        if m.group(1):
            stack.append([])
        elif m.group(2):
            v = stack.pop()
            stack[-1].append(v)
        elif m.group(3) is not None:
            stack[-1].append(m.group(3).replace('\\"', '"').replace("\\\\", "\\"))
        else:
            stack[-1].append(Sym(m.group(4)))
    return stack[0]


def q(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def dump(node, indent=0):
    tab = "\t" * indent
    if not isinstance(node, list):
        if isinstance(node, Sym):
            return str(node)
        if isinstance(node, (int, float)):
            return fmt(node)
        return q(node)
    if all(not isinstance(c, list) for c in node):
        return tab + "(" + " ".join(dump(c) for c in node) + ")"
    parts = []
    head = []
    i = 0
    while i < len(node) and not isinstance(node[i], list):
        head.append(dump(node[i]))
        i += 1
    out = tab + "(" + " ".join(head)
    for c in node[i:]:
        if isinstance(c, list):
            out += "\n" + dump(c, indent + 1)
        else:
            out += " " + dump(c)
    out += "\n" + tab + ")"
    return out


def fmt(v):
    if isinstance(v, int):
        return str(v)
    s = "%.4f" % v
    s = s.rstrip("0").rstrip(".")
    if s in ("-0", ""):
        s = "0"
    return s


def find(node, key):
    for c in node:
        if isinstance(c, list) and c and c[0] == key:
            return c
    return None


def findall(node, key):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


_lib_cache = {}


def load_lib(lib):
    if lib not in _lib_cache:
        path = os.path.join(KICAD_SYM_DIR, lib + ".kicad_sym")
        with open(path, encoding="utf-8") as f:
            tree = parse(f.read())[0]
        _lib_cache[lib] = {s[1]: s for s in findall(tree, "symbol")}
    return _lib_cache[lib]


def get_symbol(lib_id):
    """Return a flattened copy of a library symbol (resolving `extends`),
    renamed to lib_id as required inside a schematic's lib_symbols."""
    import copy
    lib, name = lib_id.split(":", 1)
    syms = load_lib(lib)
    s = copy.deepcopy(syms[name])
    ext = find(s, "extends")
    if ext:
        parent = get_symbol(lib + ":" + ext[1])
        parent_name = parent[1].split(":", 1)[1]
        # child's properties override parent's
        child_props = {p[1]: p for p in findall(s, "property")}
        newsym = [Sym("symbol"), name]
        for c in parent[2:]:
            if isinstance(c, list) and c[0] == "property" and c[1] in child_props:
                newsym.append(child_props.pop(c[1]))
            elif isinstance(c, list) and c[0] == "symbol":
                c = copy.deepcopy(c)
                c[1] = c[1].replace(parent_name + "_", name + "_", 1)
                newsym.append(c)
            else:
                newsym.append(c)
        # extra child props
        idx = max(i for i, c in enumerate(newsym)
                  if isinstance(c, list) and c[0] == "property")
        for p in child_props.values():
            idx += 1
            newsym.insert(idx, p)
        s = newsym
    s[1] = lib_id if ":" not in s[1] else s[1]
    s[1] = lib_id
    return s


def pins_of(symdef):
    """List of dicts: number, name, type, x, y, angle, unit, hidden."""
    out = []
    base = symdef[1].split(":")[-1]
    for sub in findall(symdef, "symbol"):
        m = re.match(r".*_(\d+)_(\d+)$", sub[1])
        unit, style = int(m.group(1)), int(m.group(2))
        if style == 2:
            continue
        for p in findall(sub, "pin"):
            at = find(p, "at")
            name = find(p, "name")[1]
            num = find(p, "number")[1]
            hidden = any(isinstance(c, Sym) and c == "hide" for c in p) or \
                (find(p, "hide") is not None and find(p, "hide")[1] == "yes")
            out.append(dict(number=num, name=name, type=str(p[1]),
                            x=float(at[1]), y=float(at[2]),
                            angle=float(at[3]) if len(at) > 3 else 0.0,
                            unit=unit, hidden=hidden))
    return out


def unit_count(symdef):
    units = set()
    for sub in findall(symdef, "symbol"):
        m = re.match(r".*_(\d+)_(\d+)$", sub[1])
        units.add(int(m.group(1)))
    units.discard(0)
    return max(units) if units else 1


def bbox(symdef, unit=1):
    xs, ys = [], []
    for sub in findall(symdef, "symbol"):
        m = re.match(r".*_(\d+)_(\d+)$", sub[1])
        u = int(m.group(1))
        if u not in (0, unit):
            continue

        def walk(n):
            for c in n:
                if isinstance(c, list):
                    if c[0] in ("xy", "start", "end", "center", "at", "mid") and len(c) >= 3:
                        try:
                            xs.append(float(c[1]))
                            ys.append(float(c[2]))
                        except ValueError:
                            pass
                    walk(c)
        walk(sub)
    if not xs:
        return (-2.54, -2.54, 2.54, 2.54)
    return (min(xs), min(ys), max(xs), max(ys))


if __name__ == "__main__":
    import sys
    for lid in sys.argv[1:]:
        s = get_symbol(lid)
        print("==", lid, "units", unit_count(s), "bbox", bbox(s))
        for p in pins_of(s):
            print("  u%d %-4s %-20s %-14s (%g,%g,%g)%s" % (
                p["unit"], p["number"], p["name"], p["type"], p["x"], p["y"],
                p["angle"], " H" if p["hidden"] else ""))
