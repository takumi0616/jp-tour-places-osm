#!/usr/bin/env python3
"""世界中版の同じ所をまとめ、知られている度合いの印を付ける。

DB の place に same_as（代表の id。代表は null）・notable（wikidata・wikipedia・heritage のどれかの札があれば 1）・
wikidata・heritage を入れ、edge の a・b を代表の id につなぎ直す（重なった矢印は 1 本・自分への矢印は消す）。
同じ所とみなす組:
  - 名前（name・name_local・name_ja・name_en のどれか）が、字の飾り・空白・記号を除いて同じ、または wikidata が同じ
  - 300 m 以内（面がある時は、囲みから 100 m 以内）
  - 観光・食事・宿・買い物の分けが同じ（wikidata が同じ組は分けを問わない）
  - 名前の含み（.8 から）：観光・宿で種類が同じ・150 m 以内（.9 から、面のある所は囲みの中も）・片方の名前がもう片方を含み、短い方が長い方の半分以上
代表：日本語の名前がある所 → 面がある所 → 知られている所 → id の小さい所
人が確かめて同じ所とした組を足す時は、環境変数 SAME_LINK に JSON（[{"ids": ["osm:n1", "osm:w2"], "why": "…"}]）の場所を入れる（無くてよい）
使い方: python3 world_dedup.py DB.sqlite
"""
import json, math, os, sqlite3, sys, time, unicodedata
import numpy as np
from scipy.spatial import cKDTree

if len(sys.argv) < 2:
    sys.exit("使い方: python3 world_dedup.py DB.sqlite")
DB = sys.argv[1]
NEAR_M = 300
SUB_M = 150


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").lower()
    return "".join(ch for ch in s if not unicodedata.combining(ch) and ch.isalnum())


class UF:
    def __init__(self, n):
        self.p = np.arange(n)

    def find(self, x):
        r = x
        while self.p[r] != r:
            r = self.p[r]
        while self.p[x] != r:
            self.p[x], x = r, self.p[x]
        return r

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[max(a, b)] = min(a, b)


def main():
    t0 = time.time()
    c = sqlite3.connect(DB)
    c.execute("PRAGMA journal_mode=OFF"); c.execute("PRAGMA synchronous=OFF")
    cols = [r[1] for r in c.execute("PRAGMA table_info(place)")]
    for col, typ in (("same_as", "TEXT"), ("notable", "INTEGER"), ("wikidata", "TEXT"), ("heritage", "TEXT")):
        if col not in cols:
            c.execute(f"ALTER TABLE place ADD COLUMN {col} {typ}")
    rows = c.execute("SELECT rowid, id, name, name_local, name_ja, name_en, cat, lat, lon, s, w, n, e, tags, kind FROM place").fetchall()
    N = len(rows)
    print(f"{N:,} 所を読んだ（{time.time() - t0:.0f} 秒）", flush=True)
    rid = np.array([r[0] for r in rows]); ids = [r[1] for r in rows]
    cat = np.array([r[6] for r in rows], dtype=object)
    kind = [r[14] for r in rows]
    nk = [None] * N
    lat = np.array([r[7] for r in rows]); lon = np.array([r[8] for r in rows])
    box = [(r[9], r[10], r[11], r[12]) for r in rows]
    wd = [None] * N; her = [None] * N; notable = np.zeros(N, np.int8)
    keys = []
    for i, r in enumerate(rows):
        tg = json.loads(r[13]) if r[13] else {}
        wd[i] = tg.get("wikidata"); her[i] = tg.get("heritage")
        notable[i] = 1 if (tg.get("wikidata") or tg.get("wikipedia") or tg.get("heritage")) else 0
        ks = {norm(x) for x in r[2:6] if x}
        if r[6] in ("観光", "宿"):
            nk[i] = [k for k in ks if len(k) >= 4]
        for k in ks:
            if len(k) >= 2:
                keys.append((r[6] + ":" + k, i))
        if wd[i]:
            keys.append(("wd:" + wd[i], i))
    ja = np.array([bool(r[4]) for r in rows])
    del rows
    print(f"鍵 {len(keys):,}（{time.time() - t0:.0f} 秒）", flush=True)
    keys.sort()
    uf = UF(N)
    R = 6371000.0

    def dist(i, j):
        return math.hypot(math.radians(lat[i] - lat[j]) * R, math.radians(lon[i] - lon[j]) * R * math.cos(math.radians(lat[i])))

    def dist_box(i):
        sb, wb, nb, eb = box[i]
        return math.hypot(math.radians(nb - sb) * R, math.radians(eb - wb) * R * math.cos(math.radians(lat[i]))) / 2

    def close(i, j):
        if dist(i, j) <= NEAR_M:
            return True
        for a, b in ((i, j), (j, i)):   # 面の囲みの近く（100 m ≒ 0.001 度）
            s, w, n, e = box[a]
            if s is not None and s - 0.001 <= lat[b] <= n + 0.001 and w - 0.0015 <= lon[b] <= e + 0.0015:
                return True
        return False

    n_pair = 0; g0 = 0
    while g0 < len(keys):
        g1 = g0
        while g1 + 1 < len(keys) and keys[g1 + 1][0] == keys[g0][0]:
            g1 += 1
        m = [keys[x][1] for x in range(g0, g1 + 1)]
        if len(m) >= 2:
            if len(m) <= 40:
                for a in range(len(m)):
                    for b in range(a + 1, len(m)):
                        if close(m[a], m[b]):
                            uf.union(m[a], m[b]); n_pair += 1
            else:   # チェーン店など数の多い名前は、近い組だけを木で探す
                mm = np.array(m)
                xyz = np.c_[np.cos(np.radians(lat[mm])) * np.cos(np.radians(lon[mm])), np.cos(np.radians(lat[mm])) * np.sin(np.radians(lon[mm])), np.sin(np.radians(lat[mm]))]
                for a, b in cKDTree(xyz).query_pairs(NEAR_M / R):
                    uf.union(mm[a], mm[b]); n_pair += 1
        g0 = g1 + 1
    del keys
    print(f"同じ所の組 {n_pair:,}（{time.time() - t0:.0f} 秒）", flush=True)
    # 名前の含み：観光・宿で、種類が同じ・150 m 以内・片方の名前がもう片方を含み、短い方が長い方の半分以上（4 字以上）
    #   例 "Waikiki Shell" と "Waikīkī Shell Amphitheater"、"Fort De Russy" と "Fort DeRussy Beach Park"
    n_sub = 0
    for cc in ("観光", "宿"):
        sel = np.where(cat == cc)[0]
        kinds = {}
        for i in sel:
            kinds.setdefault(kind[i], []).append(i)
        for kd, mm in kinds.items():
            if len(mm) < 2:
                continue
            mm = np.array(mm)
            xyz = np.c_[np.cos(np.radians(lat[mm])) * np.cos(np.radians(lon[mm])), np.cos(np.radians(lat[mm])) * np.sin(np.radians(lon[mm])), np.sin(np.radians(lat[mm]))]
            tree = cKDTree(xyz)
            pairs = set(tree.query_pairs(SUB_M / R))
            # 面のある所は、囲みの中（100 m の余り）にある同じ種類の所とも比べる（広い面どうしの中心が離れている組。例 Fort De Russy）
            for a, i in enumerate(mm):
                sb, wb, nb, eb = box[i]
                if sb is None:
                    continue
                rr = max(dist_box(i), SUB_M) + 100
                for b in tree.query_ball_point(xyz[a], rr / R):
                    j = mm[b]
                    if b != a and sb - 0.001 <= lat[j] <= nb + 0.001 and wb - 0.0015 <= lon[j] <= eb + 0.0015:
                        pairs.add((min(a, b), max(a, b)))
            for a, b in pairs:
                i, j = mm[a], mm[b]
                hit = False
                for x in nk[i]:
                    for y in nk[j]:
                        lo_, hi_ = sorted((len(x), len(y)))
                        if lo_ >= 4 and lo_ >= 0.5 * hi_ and (x in y or y in x):
                            hit = True; break
                    if hit:
                        break
                if hit and uf.find(i) != uf.find(j):
                    uf.union(i, j); n_sub += 1
    print(f"名前の含みでまとめた組 {n_sub:,}（{time.time() - t0:.0f} 秒）", flush=True)
    # 人が確かめて同じ所とした組（環境変数 SAME_LINK の JSON：[{"ids": [...], "why": ...}]。名前が違って自動ではまとまらない所。無くてよい）
    _sl = os.environ.get("SAME_LINK")
    if _sl:
        pos = {x: k for k, x in enumerate(ids)}
        n_man = 0
        for g in json.load(open(_sl)):
            ks = [pos[x] for x in g["ids"] if x in pos]
            for k in ks[1:]:
                if uf.find(ks[0]) != uf.find(k):
                    uf.union(ks[0], k); n_man += 1
        print(f"人が確かめてまとめた組 {n_man}", flush=True)
    root = np.array([uf.find(i) for i in range(N)])
    has_box = np.array([b[0] is not None for b in box])
    # 代表を選ぶ：日本語の名前 → 面 → 知られている → id の小さい所
    order = np.lexsort((np.arange(N), -notable, -has_box.astype(int), -ja.astype(int), root))
    rep = {}
    for i in order:
        rep.setdefault(root[i], i)
    same = [None] * N; n_dup = 0
    for i in range(N):
        r = rep[root[i]]
        if r != i:
            same[i] = ids[r]; n_dup += 1
    print(f"まとめた所 {n_dup:,}（代表に寄せた）（{time.time() - t0:.0f} 秒）", flush=True)
    c.executemany("UPDATE place SET same_as=?, notable=?, wikidata=?, heritage=? WHERE rowid=?",
                  zip(same, notable.tolist(), wd, her, rid.tolist()))
    c.commit()
    # 矢印を代表につなぎ直す
    c.execute("CREATE TEMP TABLE m (dup TEXT PRIMARY KEY, rep TEXT)")
    c.executemany("INSERT INTO m VALUES (?,?)", [(ids[i], same[i]) for i in range(N) if same[i]])
    c.execute("UPDATE edge SET a=(SELECT rep FROM m WHERE dup=edge.a) WHERE a IN (SELECT dup FROM m)")
    c.execute("UPDATE edge SET b=(SELECT rep FROM m WHERE dup=edge.b) WHERE b IN (SELECT dup FROM m)")
    c.execute("DELETE FROM edge WHERE a=b")
    c.execute("CREATE TABLE edge2 AS SELECT a, b, type, max(w) AS w FROM edge GROUP BY a, b, type")
    c.execute("DROP TABLE edge"); c.execute("ALTER TABLE edge2 RENAME TO edge")
    c.execute("CREATE INDEX edge_a ON edge(a)")
    c.commit()
    print(c.execute("SELECT type, count(*) FROM edge GROUP BY type").fetchall(), "知られている所", int(notable.sum()), f"（{time.time() - t0:.0f} 秒）")


if __name__ == "__main__":
    main()
