"""Where a difference comes from: the detectors (the real scene lacks, adds or changes the item), the reader, or the perfect scene.

`scene_diff(real, perfect)` matches the items of a real crop scene with those of the perfect scene of the same crop (both in crop
pixels) and lists, per perfect item, its real partner and the fields in which they differ:

- heads: same pentagrama, centres within 0.5 space; fields `place`, `sign` (the kind of the alteración attached to it), `figure` (kind and
  figure of its owners), `puntillos` (the largest order of the dots of its owner), `size` (small, adorno), `stems` (up of the owner's palo),
  `grupo` (the whole grupo: members, counts, sides), `column` (centres more than 0.25 space apart in x);
- bars within 0.5 space (field `kind`); claves (same pentagrama, within 1 space; `kind`); armaduras (within 2 spaces; `kind`, `count`);
  octavas (same pentagrama and kind, the start x and the end x within 1 space when the line has them; `has`); trinos (the same head; `kind`,
  `alteracion`, `wave` end within 1 space); numeros (same n, within 2 spaces; `grupo`); silencios (same pentagrama, centres within 0.5 space; `kind`).

`causes(rows, ...)` gives each difference of `measure.py` a cause:

- `detector`: the matched real item is missing, extra, or differs in the field that the difference names (bars: `segmenter`);
- `reader`: the real item is as the perfect one (or the real scene is the perfect one): the reader's fault;
- `perfect-est`: the perfect item has an estimated box (palo, sign, dot...): neither can be told;
- `no-detector`: a tie (`~`): no detector exists for it; `unknown`: the item of the perfect scene could not be found from the row.
`ctx` differences are `reader`. Proof: `scene_diff(perfect, perfect)` has no difference (tests).
"""

from __future__ import annotations

import math
from collections import defaultdict

SPACE = 24.0
HEAD_NEAR = 0.5 * SPACE
COLUMN_DX = 0.25 * SPACE
BAR_NEAR = 0.5 * SPACE
CLAVE_NEAR = 1.0 * SPACE
ARMADURA_NEAR = 2.0 * SPACE
OCTAVA_NEAR = 1.0 * SPACE
WAVE_NEAR = 1.0 * SPACE
NUMERO_NEAR = 2.0 * SPACE
SILENCIO_NEAR = 0.5 * SPACE
BAR_KIND = {"start": "normal"}


def _c(b):
    return (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0


def _greedy(pairs):
    """pairs: (distance, p, r); one to one, nearest first -> {p: r}."""
    out, used = {}, set()
    for d, p, r in sorted(pairs, key=lambda t: t[0]):
        if p not in out and r not in used:
            out[p] = r
            used.add(r)
    return out


def staff_map(real: dict, perfect: dict) -> dict:
    """real staff index -> perfect staff index, by the y of the staffs (the crop scene keeps the línea's indices)."""

    def ymid(st):
        rows = st["lines"]
        r = rows[len(rows) // 2]
        return (r[1] + r[5]) / 2.0

    py = {s["index"]: ymid(s) for s in perfect["staffs"]}
    out = {}
    for s in real["staffs"]:
        y = ymid(s)
        out[s["index"]] = min(py, key=lambda i: abs(py[i] - y)) if py else None
    return out


# ------------------------------------------------------------------ what a scene says about a head


class _Info:
    def __init__(self, scene):
        self.scene = scene
        self.heads = {h["id"]: h for h in scene["heads"]}
        self.owners = defaultdict(list)  # head -> [(kind, id, item/member, parent)]
        for g in scene["grupos"]:
            for m in g["members"]:
                for h in m["heads"]:
                    self.owners[h].append(("grupo", g["id"], m, g))
        for f in scene["figuras"]:
            for h in f["heads"]:
                self.owners[h].append(("figura", f["id"], f, f))
        for a in scene["adornos"]:
            for m in a["members"]:
                for h in m["heads"]:
                    self.owners[h].append(("adorno", a["id"], m, a))
        self.alt = defaultdict(list)
        for a in scene["alteraciones"]:
            if a.get("head"):
                self.alt[a["head"]].append(a)
        self.dots = defaultdict(list)
        for p in scene["puntillos"]:
            if p.get("of") == "nota" and p.get("head"):
                self.dots[p["head"]].append(p)

    def owner_sig(self, hid):
        out = set()
        for kind, _, item, parent in self.owners.get(hid, []):
            out.add((kind, item.get("figure"), bool(parent.get("slash")) if kind == "adorno" else False))
        return frozenset(out) or frozenset({("orphan", None, False)})

    def unit_heads(self, hid):
        s = {hid}
        for kind, _, item, _ in self.owners.get(hid, []):
            s |= set(item["heads"])
        return s

    def sign(self, hid):
        a = self.alt.get(hid)
        return a[0]["kind"] if a else None

    def dot(self, hid):
        mx = 0
        for h in self.unit_heads(hid):
            for p in self.dots.get(h, []):
                mx = max(mx, p.get("order") or 0)
        return mx

    def small(self, hid):
        h = self.heads[hid]
        return bool(h.get("small")) or any(k == "adorno" for k, *_ in self.owners.get(hid, []))

    def ups(self, hid):
        out = set()
        for kind, _, item, _ in self.owners.get(hid, []):
            if item.get("palo") is not None and item.get("up") is not None:
                out.add(bool(item["up"]))
        return frozenset(out)

    def est_owner(self, hid):
        for kind, _, item, parent in self.owners.get(hid, []):
            if item.get("est") or parent.get("est"):
                return True
        return False


def _grupo_sigs(info, hmap):
    """For each head in a grupo or an adorno grupo: the signature of its whole grupo, the heads mapped through `hmap` (None stays None)."""
    out = {}
    for kind, items in (("grupo", info.scene["grupos"]), ("adorno", info.scene["adornos"])):
        for g in items:
            if kind == "adorno" and g.get("kind") != "grupo":
                continue
            sig = frozenset(
                (frozenset(hmap(h) for h in m["heads"]), m.get("left"), m.get("right"), bool(m.get("up"))) for m in g["members"]
            )
            for m in g["members"]:
                for h in m["heads"]:
                    out.setdefault(h, set()).add((kind, sig))
    return out


# ------------------------------------------------------------------ the diff


def scene_diff(real: dict, perfect: dict) -> dict:
    """See the module doc. Result: {"map": staff map, "heads": {pid: {"real": rid|None, "fields": [...]}}, "extra_heads": [rid], and for
    each of bars, claves, armaduras, octavas, trinos, numeros, silencios: {"p2r": {index: index}, "fields": {index: [...]}, "extra": [index]}}."""
    pm = staff_map(real, perfect)
    P, R = _Info(perfect), _Info(real)
    pairs = []
    for ph in perfect["heads"]:
        pc = _c(ph["box"])
        for rh in real["heads"]:
            if pm.get(rh["pentagrama"]) != ph["pentagrama"]:
                continue
            rc = _c(rh["box"])
            d = math.hypot(pc[0] - rc[0], pc[1] - rc[1])
            if d <= HEAD_NEAR:
                pairs.append((d, ph["id"], rh["id"]))
    match = _greedy(pairs)
    inv = {r: p for p, r in match.items()}
    p_grupo = _grupo_sigs(P, lambda h: match.get(h))
    r_grupo = _grupo_sigs(R, lambda h: h)
    heads = {}
    for ph in perfect["heads"]:
        pid = ph["id"]
        rid = match.get(pid)
        f = []
        if rid is not None:
            rh = R.heads[rid]
            if rh["place"] != ph["place"]:
                f.append("place")
            if R.sign(rid) != P.sign(pid):
                f.append("sign")
            if R.owner_sig(rid) != P.owner_sig(pid):
                f.append("figure")
            if R.dot(rid) != P.dot(pid):
                f.append("puntillos")
            if R.small(rid) != P.small(pid):
                f.append("size")
            pu, ru = P.ups(pid), R.ups(rid)
            if pu and ru and pu != ru:
                f.append("stems")
            if p_grupo.get(pid, set()) != r_grupo.get(rid, set()):
                f.append("grupo")
            if abs(_c(rh["box"])[0] - _c(ph["box"])[0]) > COLUMN_DX:
                f.append("column")
        heads[pid] = {"real": rid, "fields": f}
    out = {"map": pm, "heads": heads, "extra_heads": [h["id"] for h in real["heads"] if h["id"] not in inv], "hmatch": match}

    def pent(rp):
        return pm.get(rp)

    def section(name, pitems, ritems, near, key, fields):
        pairs = []
        for i, p in enumerate(pitems):
            for j, r in enumerate(ritems):
                d = key(p, r)
                if d is not None and d <= near:
                    pairs.append((d, i, j))
        p2r = _greedy(pairs)
        used = set(p2r.values())
        out[name] = {
            "p2r": p2r,
            "fields": {i: (fields(pitems[i], ritems[p2r[i]]) if i in p2r else []) for i in range(len(pitems))},
            "extra": [j for j in range(len(ritems)) if j not in used],
        }

    bk = lambda k: BAR_KIND.get(k, k)  # noqa: E731
    section("bars", perfect["bars"], real["bars"], BAR_NEAR, lambda p, r: abs(p["x"] - r["x"]),
            lambda p, r: [] if bk(p["kind"]) == bk(r["kind"]) else ["kind"])
    section("claves", perfect["claves"], real["claves"], CLAVE_NEAR,
            lambda p, r: abs(_c(p["box"])[0] - _c(r["box"])[0]) if pent(r["pentagrama"]) == p["pentagrama"] else None,
            lambda p, r: [] if p["kind"] == r["kind"] else ["kind"])
    section("armaduras", perfect["armaduras"], real["armaduras"], ARMADURA_NEAR,
            lambda p, r: abs(_c(p["box"])[0] - _c(r["box"])[0]) if pent(r["pentagrama"]) == p["pentagrama"] else None,
            lambda p, r: [k for k in ("kind", "count") if p[k] != r[k]])

    def oct_key(p, r):
        if pent(r["pentagrama"]) != p["pentagrama"] or r["kind"] != p["kind"]:
            return None
        d = 0.0
        if p["has_start"] and r["has_start"]:
            d = max(d, abs(p["x0"] - r["x0"]))
        if p["has_end"] and r["has_end"]:
            d = max(d, abs(p["x1"] - r["x1"]))
        if not ((p["has_start"] and r["has_start"]) or (p["has_end"] and r["has_end"])):
            d = abs(_c(p["linea"])[0] - _c(r["linea"])[0]) if p.get("linea") and r.get("linea") else 1e9
        return d

    section("octavas", perfect["octavas"], real["octavas"], OCTAVA_NEAR, oct_key,
            lambda p, r: [] if (p["has_start"], p["has_end"]) == (r["has_start"], r["has_end"]) else ["has"])

    def trino_key(p, r):
        if p.get("head") is None or r.get("head") is None:
            return None
        return 0.0 if match.get(p["head"]) == r["head"] else None

    def trino_fields(p, r):
        f = []
        if p["kind"] != r["kind"]:
            f.append("kind")
        pa, ra = (p.get("alteracion") or {}).get("kind"), (r.get("alteracion") or {}).get("kind")
        if pa != ra:
            f.append("alteracion")
        if p.get("wave") and r.get("wave") and abs(p["wave"][2] - r["wave"][2]) > WAVE_NEAR:
            f.append("wave")
        elif bool(p.get("wave")) != bool(r.get("wave")) and p["kind"] == r["kind"] == "tr-zigzag":
            f.append("wave")
        return f

    section("trinos", perfect["trinos"], real["trinos"], 0.0, trino_key, trino_fields)

    def grupo_heads(scene, gid):
        for g in list(scene["grupos"]) + list(scene["adornos"]):
            if g["id"] == gid:
                return {h for m in g["members"] for h in m["heads"]}
        return set()

    def num_key(p, r):
        if p["n"] != r["n"] or pent(r["pentagrama"]) != p["pentagrama"]:
            return None
        a, b = _c(p["box"]), _c(r["box"])
        return math.hypot(a[0] - b[0], a[1] - b[1])

    def num_fields(p, r):
        ph = {match.get(h) for h in grupo_heads(perfect, p.get("grupo"))} if p.get("grupo") else set()
        rh = grupo_heads(real, r.get("grupo")) if r.get("grupo") else set()
        return [] if ph == rh else ["grupo"]

    section("numeros", perfect["numeros"], real["numeros"], NUMERO_NEAR, num_key, num_fields)
    section("silencios", perfect["silencios"], real["silencios"], SILENCIO_NEAR,
            lambda p, r: math.hypot(*(a - b for a, b in zip(_c(p["box"]), _c(r["box"])))) if pent(r["pentagrama"]) == p["pentagrama"] else None,
            lambda p, r: [] if p["kind"] == r["kind"] else ["kind"])
    return out


def n_differences(d: dict) -> int:
    """How many things differ in a scene diff (0 for a scene against itself)."""
    n = len(d["extra_heads"]) + sum(1 for h in d["heads"].values() if h["real"] is None or h["fields"])
    for name in ("bars", "claves", "armaduras", "octavas", "trinos", "numeros", "silencios"):
        s = d[name]
        n += len(s["extra"]) + sum(1 for i in s["fields"] if i not in s["p2r"] or s["fields"][i])
    return n


# ------------------------------------------------------------------ the cause of each difference

HEAD_FIELDS = ("sign", "figure", "puntillos", "size", "stems", "grupo", "column")


class Causes:
    """The causes of the rows of one crop. `boxes`: the reader's boxes.json in crop pixels; `bar_x`: the x of the reader's scene bars by index."""

    def __init__(self, real: dict, perfect: dict, boxes: dict | None, bar_x=None):
        self.real, self.perfect, self.boxes = real, perfect, boxes or {}
        self.d = scene_diff(real, perfect)
        self.P, self.R = _Info(perfect), _Info(real)
        self.bar_x = bar_x or (lambda i: None)
        ht = perfect.get("perfect", {}).get("head_truth", {})
        self.by_line = defaultdict(list)  # (1-based truth line, staff, place) -> perfect head ids
        for hid, t in ht.items():
            h = self.P.heads[hid]
            self.by_line[(t["line"] + 1, t["part"], h["place"])].append(hid)
        self.marks = defaultdict(list)  # (1-based line, kind) -> provenance
        for m in perfect.get("perfect", {}).get("marks", []):
            self.marks[(m["line"], m["kind"])].append(m)
        self.inv = {r: p for p, r in self.d["hmatch"].items()}

    # ---- helpers
    def _perfect_head(self, line, staff, place):
        if place is None:  # a unit's grupo difference: a head of that unit that has a grupo (else any)
            ids = [h for (ln, st, _), v in self.by_line.items() if ln == line and st == staff for h in v]
            ids.sort(key=lambda h: not any(k == "grupo" or (k == "adorno") for k, *_ in self.P.owners.get(h, [])))
            return ids[0] if ids else None
        ids = self.by_line.get((line, staff, place))
        return ids[0] if ids else None

    def _real_head_at(self, box):
        if not box:
            return None
        c = _c(box)
        best, bd = None, 8.0
        for h in self.real["heads"]:
            d = math.hypot(c[0] - _c(h["box"])[0], c[1] - _c(h["box"])[1])
            if d < bd:
                best, bd = h["id"], d
        return best

    def _read_head(self, row):
        """The real head id of the read head that a row names (an extra head), from boxes.json."""
        name = (row.get("_r_name") or "")
        for e in self.boxes.get("heads", []):
            if e.get("line") == (row.get("read_line") or 0) - 1 and e.get("part") == row.get("_r_staff") and e.get("name") == name:
                return self._real_head_at(e.get("box"))
        return None

    def _est_head_field(self, pid, field):
        ph = self.P.heads[pid]
        if ph.get("est"):
            return True
        if field == "sign":
            return any(a.get("est") for a in self.P.alt.get(pid, []))
        if field == "puntillos":
            return any(p.get("est") for h in self.P.unit_heads(pid) for p in self.P.dots.get(h, []))
        if field in ("figure", "stems", "grupo", "column"):
            return self.P.est_owner(pid)
        return False

    # ---- one row
    def of(self, row: dict) -> tuple[str, str]:
        kind = row["kind"]
        try:
            if kind.startswith("head:"):
                return self._head(row, kind.split(":", 1)[1])
            if kind in ("ctx:clef", "ctx:key", "unreadable"):
                return "reader", kind
            return self._mark(row, kind.split(":", 1))
        except Exception as e:  # noqa: BLE001 - a cause is never worth a crash
            return "unknown", f"{type(e).__name__}: {e}"

    def _head(self, row, what):
        if what == "extra":
            rid = self._read_head(row)
            if rid is None:
                return "unknown", "the read head has no box"
            if rid not in self.inv:
                return "detector", "extra real head"
            pid = self.inv[rid]
            if "place" in self.d["heads"][pid]["fields"]:
                return "detector", "real head on another place than the perfect one"
            if self.P.heads[pid].get("est"):
                return "perfect-est", "estimated head"
            return "reader", "extra head of a matched real head"
        if what == "tie":
            return "no-detector", "ties have no detector"
        pid = self._perfect_head(row["truth_line"], row.get("_t_staff"), row.get("_t_place"))
        if pid is None:
            return "unknown", "perfect head not found"
        info = self.d["heads"][pid]
        if self.P.heads[pid].get("est") and what in ("missing", "column"):
            return "perfect-est", "estimated head"
        if what == "missing":
            if info["real"] is None:
                return "detector", "no real head there"
            if "place" in info["fields"]:
                return "detector", "real head on another place"
            return "reader", "real head is there"
        if info["real"] is None:
            return "detector", "no real head there"
        if self._est_head_field(pid, what):
            return "perfect-est", f"estimated {what}"
        if what in ("adorno",):
            what = "size"
        if what in info["fields"]:
            return "detector", f"real {what} differs"
        if "place" in info["fields"]:
            return "detector", "real head on another place"
        return "reader", f"real {what} is as the perfect one"

    # ---- marks
    def _items(self, lst, line, kind):
        out = []
        for m in self.marks.get((line, kind), []):
            if m.get("list") == lst and m.get("index") is not None:
                out.append(m["index"])
        return out

    def _item_status(self, lst, idxs, items):
        """'missing' | 'diff:<f>' | 'est' | 'ok' over perfect items `idxs` of list `lst`."""
        s = self.d[lst]
        for i in idxs:
            if items[i].get("est"):
                return "est"
        for i in idxs:
            if i not in s["p2r"]:
                return "missing"
        for i in idxs:
            if s["fields"][i]:
                return "diff:" + ",".join(s["fields"][i])
        return "ok"

    def _mark(self, row, parts):
        mk, state = parts[0], parts[1]
        line = row["truth_line"] if row["truth_line"] != "" else None
        rl = row["read_line"] if row["read_line"] != "" else None
        if mk == "bar":
            if state == "extra":
                x = self._read_mark_x(row, "bar")
                if x is None:
                    return "unknown", "extra bar not located"
                j = next((j for j, b in enumerate(self.real["bars"]) if abs(b["x"] - x) <= 2.0), None)
                if j is None or j in self.d["bars"]["extra"]:
                    return "segmenter", "extra real bar"
                return "reader", "bar at a matched real bar"
            idxs = self._items("bars", line, "bar")
            if not idxs:
                return "unknown", "perfect bar not found"
            st = self._item_status("bars", idxs, self.perfect["bars"])
            return self._status_cause(st, "segmenter")
        if mk in ("clef", "key"):
            lst = "claves" if mk == "clef" else "armaduras"
            if state == "extra":
                box = self._read_mark_box(row, mk)
                if box is not None and self._outside(box):
                    return "reader", f"{mk} written from outside the crop"
                j = self._nearest(self.real[lst], box)
                if j is None:
                    return "unknown", f"extra {mk} not located"
                return ("detector", f"extra real {mk}") if j in self.d[lst]["extra"] else ("reader", f"{mk} at a matched real item")
            idxs = self._items(lst, line, mk)
            if not idxs:
                return "unknown", f"perfect {mk} not found"
            return self._status_cause(self._item_status(lst, idxs, self.perfect[lst]), "detector")
        if mk == "octava":
            if state == "extra":
                j = self._extra_octava(row)
                if j is None:
                    return "unknown", "extra octava not located"
                return ("detector", "extra real octava") if j in self.d["octavas"]["extra"] else ("reader", "octava at a matched real octava")
            idxs = self._items("octavas", line, "octava")
            if not idxs:
                return "unknown", "perfect octava not found"
            return self._status_cause(self._item_status("octavas", idxs, self.perfect["octavas"]), "detector")
        if mk == "rest":
            return self._rest(row, state, line)
        if mk in ("trino", "zzend", "number"):
            return self._trino_number(row, mk, state)
        return "unknown", f"kind {mk}"

    def _status_cause(self, st, who):
        if st == "est":
            return "perfect-est", "estimated box"
        if st == "missing":
            return who, "no matching real item"
        if st.startswith("diff"):
            return who, "real " + st
        return "reader", "real item is as the perfect one"

    def _entries(self, kind):
        return [e for e in self.boxes.get("marks", []) if e.get("kind") == kind]

    def _read_mark_x(self, row, kind):
        rl = row["read_line"]
        for e in self._entries(kind):
            if rl != "" and e.get("line") == rl - 1:
                if e.get("box"):
                    return _c(e["box"])[0]
                if e.get("id") is not None:
                    return self.bar_x(e["id"])
        return None

    def _read_mark_box(self, row, kind):
        rl = row["read_line"]
        for e in self._entries(kind):
            if rl != "" and e.get("line") == rl - 1 and e.get("box"):
                return e["box"]
        return None

    def _outside(self, box):
        W, H = self.real["image"]["size"]
        cx, cy = _c(box)
        return not (0 <= cx <= W and 0 <= cy <= H)

    def _nearest(self, items, box):
        if not box:
            return None
        c = _c(box)
        best, bd = None, 60.0
        for j, it in enumerate(items):
            d = abs(_c(it["box"])[0] - c[0])
            if d < bd:
                best, bd = j, d
        return best

    def _extra_octava(self, row):
        rl = row["read_line"]
        for kind in ("8va", "8vb", "15ma", "15mb"):
            for e in self._entries(kind):
                if rl != "" and e.get("line") == rl - 1:
                    if e.get("box"):
                        c = _c(e["box"])[0]
                        for j, o in enumerate(self.real["octavas"]):
                            if o["kind"] == kind and o["x0"] - 30 <= c <= o["x1"] + 30:
                                return j
                    for j, o in enumerate(self.real["octavas"]):
                        if o["kind"] == kind:
                            return j
        return None

    def _rest(self, row, state, line):
        if state == "extra":
            rl = row["read_line"]
            for e in self._entries("rest"):
                if rl != "" and e.get("line") == rl - 1 and e.get("box"):
                    c = _c(e["box"])
                    for j, s in enumerate(self.real["silencios"]):
                        if math.hypot(c[0] - _c(s["box"])[0], c[1] - _c(s["box"])[1]) <= 24:
                            return ("detector", "extra real silencio") if j in self.d["silencios"]["extra"] else ("reader", "silencio matched")
            return "unknown", "extra rest not located"
        gaps = [m["gap"] for m in self.marks.get((line, "rest"), [])]
        if not gaps:
            return "unknown", "perfect rest not found"
        gl, gr = gaps[0]
        pidx = [i for i, s in enumerate(self.perfect["silencios"]) if gl - 8 <= _c(s["box"])[0] <= gr + 8]
        if not pidx:
            return "unknown", "no perfect silencio in the gap"
        if any(self.perfect["silencios"][i].get("est") for i in pidx):
            return "perfect-est", "estimated silencio"
        st = self._item_status("silencios", pidx, self.perfect["silencios"])
        return self._status_cause(st, "detector")

    def _trino_number(self, row, mk, state):
        # the trino or number item of the row: through the heads of its truth lines
        tl = row.get("_tlines") or ([row["truth_line"]] if row["truth_line"] != "" else [])
        if state == "extra":
            rl = row["read_line"]
            rhs = {self._real_head_at(e.get("box")) for e in self.boxes.get("heads", []) if rl != "" and e.get("line") == rl - 1}
            if mk == "number":
                for r in self.real["numeros"]:
                    g = {h for gg in list(self.real["grupos"]) + list(self.real["adornos"]) if gg["id"] == r.get("grupo") for m in gg["members"] for h in m["heads"]}
                    if g & rhs:
                        j = self.real["numeros"].index(r)
                        return ("detector", "extra real numero") if j in self.d["numeros"]["extra"] else ("reader", "numero matched")
                return "unknown", "extra number not located"
            for j, t in enumerate(self.real["trinos"]):
                if t.get("head") in rhs:
                    return ("detector", "extra real trino") if j in self.d["trinos"]["extra"] else ("reader", "trino matched")
            return "unknown", "extra trino not located"
        lines0 = {x - 1 for x in tl}
        ht = self.perfect["perfect"]["head_truth"]
        if mk == "number":
            cand = []
            for i, n in enumerate(self.perfect["numeros"]):
                gh = {h for gg in list(self.perfect["grupos"]) + list(self.perfect["adornos"]) if gg["id"] == n.get("grupo") for m in gg["members"] for h in m["heads"]}
                if any(ht[h]["line"] in lines0 for h in gh if h in ht):
                    cand.append(i)
            if not cand:
                return "unknown", "perfect numero not found"
            return self._status_cause(self._item_status("numeros", cand, self.perfect["numeros"]), "detector")
        cand = [i for i, t in enumerate(self.perfect["trinos"]) if t.get("head") in ht and ht[t["head"]]["line"] in lines0]
        if not cand and mk == "zzend":
            # a zzend line: the trino of its pentagrama that comes before it
            cand = [i for i, t in enumerate(self.perfect["trinos"]) if t["kind"] == "tr-zigzag"]
        if not cand:
            return "unknown", "perfect trino not found"
        st = self._item_status("trinos", cand, self.perfect["trinos"])
        if mk == "zzend" and st.startswith("diff") and "wave" not in st:
            st = "ok"
        if mk == "trino" and st.startswith("diff") and st == "diff:wave":
            st = "ok"
        return self._status_cause(st, "detector")
