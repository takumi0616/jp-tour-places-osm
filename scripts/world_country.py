#!/usr/bin/env python3
"""世界中版の所に国（ISO 3166-1 の 2 文字）を付ける。

国の境は admin2.osm.pbf（planet から admin_level=2 の relation を切り出した物）の面。
所の点がどの面に入るかを shapely で調べ、place.country に入れる。順は次のとおり。
1. 面に入る所：小さい国から（飛び地・入れ子を先に）。
2. 面が作れない国（11/09：インドの境の線がブータンとの境で 606 m 途切れていて、インド全体が抜けていた）は、
   relation の外側の線をつなぎ、2 km 以内の端どうしを線で閉じてから面にする（repair）。
3. 国の面が無く、境の線だけがある所（TERR：西岸・ガザ＝PS・西サハラ＝EH）は、その線の囲みの中で、どの面にも入らない所。
4. 南緯 60 度より南は南極（AQ）。
5. それでも無い所（海沿いの境のずれなど）は、近い国の面から 5 km 以内なら、その国。同じ近さの国が 2 つ以上なら前の国を残す。残りは null。
書くのは前と変わった所だけ（全部を書き直さない・途中で止まっても前の値が残る）。
使い方: python3 world_country.py admin2.osm.pbf DB.sqlite [--dry]
"""
import collections, itertools, math, os, sqlite3, sys, time
import numpy as np
import osmium, shapely
from shapely import wkb
from shapely.geometry import LineString

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
DRY = "--dry" in sys.argv
if len(ARGS) < 2:
    sys.exit("使い方: python3 world_country.py admin2.osm.pbf DB.sqlite [--dry]")
ADM, DB = ARGS[0], ARGS[1]
TERR = {"PS": (13563067, 13563071),   # Extent of Palestinian Claim at Gaza・Line of Control Between Israel and West Bank
        "EH": (9520224, 5441968)}     # Extent of Western Sahara Claim with Morocco・Sahrawi Arab Democratic Republic
GAP = 0.02   # 線の端を閉じる上限（度・約 2 km）


class A(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.f = osmium.geom.WKBFactory(); self.c = []; self.bad = {}

    def area(self, a):
        t = a.tags
        if t.get("boundary") != "administrative" or t.get("admin_level") != "2" or a.from_way():
            return
        iso = t.get("ISO3166-1:alpha2") or t.get("ISO3166-1")
        if not iso or len(iso) != 2:
            return
        try:
            g = wkb.loads(self.f.create_multipolygon(a), hex=True)
        except Exception:
            self.bad[a.orig_id()] = iso.upper()
            return
        self.c.append((iso.upper(), g))


def lines_of(rids):
    """relation の線（役割ごと）を取る。"""
    mem = {}

    class R(osmium.SimpleHandler):
        def relation(self, r):
            if r.id in rids:
                mem[r.id] = [(m.ref, m.role) for m in r.members if m.type == "w"]
    R().apply_file(ADM)
    need = {w for v in mem.values() for w, _ in v}
    ls = {}

    class W(osmium.SimpleHandler):
        def way(self, w):
            if w.id in need:
                try:
                    ls[w.id] = LineString([(n.lon, n.lat) for n in w.nodes])
                except Exception:
                    pass
    W().apply_file(ADM, locations=True, idx="flex_mem")
    return {r: [(ls[w], role) for w, role in v if w in ls] for r, v in mem.items()}


def repair(outer, inner):
    parts = list(shapely.get_parts(shapely.line_merge(shapely.union_all(outer))))
    ends = collections.Counter()
    for p in parts:
        if not p.is_closed:
            ends[p.coords[0]] += 1; ends[p.coords[-1]] += 1
    loose = [e for e, n in ends.items() if n == 1]
    used, add = set(), []
    for d, a, b in sorted((math.dist(a, b), a, b) for a, b in itertools.combinations(loose, 2)):
        if d > GAP:
            break
        if a not in used and b not in used:
            used |= {a, b}; add.append((LineString([a, b]), d))
    faces = shapely.get_parts(shapely.polygonize(list(shapely.get_parts(shapely.union_all(parts + [x for x, _ in add])))))
    g = shapely.union_all(faces) if len(faces) else None
    if g is not None and inner:
        holes = shapely.get_parts(shapely.polygonize(list(shapely.get_parts(shapely.union_all(inner)))))
        if len(holes):
            g = g.difference(shapely.union_all(holes))
    return g, [(round(d * 111000), x.coords[0]) for x, d in add], len(loose) - 2 * len(add)


def main():
    t0 = time.time()
    h = A()
    h.apply_file(ADM, locations=True, idx="flex_mem")
    print(f"国の面 {len(h.c)}・作れない面 {len(h.bad)}（{time.time() - t0:.0f} 秒）", flush=True)
    rel = lines_of(set(h.bad) | {r for v in TERR.values() for r in v})
    for rid, iso in h.bad.items():
        ls = rel.get(rid, [])
        g, gaps, left = repair([x for x, r in ls if r in ("outer", "")], [x for x, r in ls if r == "inner"])
        ok = g is not None and not g.is_empty and left == 0
        print(f"直す {iso}（relation {rid}）：閉じた途切れ {gaps}・閉じられない端 {left}・面 {round(g.area, 1) if g is not None else None}"
              f"{'' if ok else ' → 使わない'}", flush=True)
        if ok:
            h.c.append((iso, g))
    box = {}
    for iso, rids in TERR.items():
        ls = [x for r in rids for x, _ in rel.get(r, [])]
        if ls:
            w, s, e, n = shapely.union_all(ls).bounds
            box[iso] = (w - 0.02, s - 0.02, e + 0.02, n + 0.02)
    print("線だけの所の囲み", {k: [round(v, 2) for v in b] for k, b in box.items()}, flush=True)

    c = sqlite3.connect(DB)
    cols = [r[1] for r in c.execute("PRAGMA table_info(place)")]
    if "country" not in cols:
        c.execute("ALTER TABLE place ADD COLUMN country TEXT")
    rows = c.execute("SELECT rowid, lat, lon, country FROM place").fetchall()
    rid = np.array([r[0] for r in rows]); lat = np.array([r[1] for r in rows]); lon = np.array([r[2] for r in rows])
    old = np.array([r[3] for r in rows], dtype=object)
    del rows
    cc = np.full(len(rid), None, dtype=object)
    how = collections.Counter()
    for iso, g in sorted(h.c, key=lambda x: x[1].area):
        w, s, e, n = g.bounds
        m = np.where((cc == None) & (lon >= w) & (lon <= e) & (lat >= s) & (lat <= n))[0]   # noqa: E711
        if len(m) == 0:
            continue
        shapely.prepare(g)
        inside = shapely.contains_xy(g, lon[m], lat[m])
        cc[m[inside]] = iso
    how["面"] = int((cc != None).sum())   # noqa: E711
    for iso, (w, s, e, n) in box.items():
        m = np.where((cc == None) & (lon >= w) & (lon <= e) & (lat >= s) & (lat <= n))[0]   # noqa: E711
        cc[m] = iso; how[f"線の囲み {iso}"] = len(m)
    m = np.where((cc == None) & (lat <= -60))[0]   # noqa: E711
    cc[m] = "AQ"; how["南極"] = len(m)
    miss = np.where(cc == None)[0]   # noqa: E711
    if len(miss):
        tree = shapely.STRtree([g for _, g in h.c])
        pts = shapely.points(lon[miss], lat[miss])
        i_pt, i_g = tree.query_nearest(pts, max_distance=0.05, return_distance=False, all_matches=True)
        for p, k in zip(i_pt.tolist(), i_g.tolist()):   # 同じ近さの国が 2 つ以上（国境の線の上の山など）は、前の国を残す（版ごとに揺れない）
            j = miss[p]; iso = h.c[k][0]
            if cc[j] is None or (iso == old[j] and cc[j] != old[j]):
                cc[j] = iso
        how["5 km 以内"] = len(set(i_pt.tolist()))
    how["無い"] = int((cc == None).sum())   # noqa: E711
    print("付け方", dict(how), f"{time.time() - t0:.0f} 秒", flush=True)
    ch = np.where(cc != old)[0]
    print(f"変わる所 {len(ch):,}", flush=True)
    print("前→後（多い順）", collections.Counter((old[i], cc[i]) for i in ch).most_common(40), flush=True)
    if DRY:
        print("試しだけ・書いていない"); return
    keep = os.path.join(os.path.dirname(DB), f"country_prev_{time.strftime('%Y%m%d_%H%M%S')}.tsv")   # 変える前の値の控え
    with open(keep, "w") as f:
        f.writelines(f"{int(rid[i])}\t{old[i] or ''}\t{cc[i] or ''}\n" for i in ch)
    print("変える前の値の控え", keep, flush=True)
    c.executemany("UPDATE place SET country=? WHERE rowid=?", ((cc[i], int(rid[i])) for i in ch))
    c.execute("CREATE INDEX IF NOT EXISTS place_country ON place(country)")
    c.commit()
    print(c.execute("SELECT count(*) FROM place WHERE country IS NULL").fetchone(), "国の無い所", f"{time.time() - t0:.0f} 秒")
    print(c.execute("SELECT country, count(*) FROM place GROUP BY country ORDER BY 2 DESC LIMIT 15").fetchall())


if __name__ == "__main__":
    main()
