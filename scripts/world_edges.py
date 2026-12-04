#!/usr/bin/env python3
"""世界中版の所どうしの相性（near・alt・combo）を作る。

DB の place から作り、同じ DB の edge 表（a, b, type, w）に入れる。決まり:
  near  … 観光の所から、近い観光の所 2 つ（25 km 以内）。w = max(0.25, 0.6 × (1 − d/25))
  alt   … 屋外の観光の所から、近い屋内の観光の所 3 つ（30 km 以内）。w = 0.85 − 0.25 × d/30
  combo … 体を動かす・濡れる所から、近い温泉か町歩きの所 1 つ（25 km 以内）。w = 0.55
          観光の所から、近い食事の所 2 つ（1 km 以内）。w = 0.6 − 0.3 × d
使い方: python3 world_edges.py DB.sqlite [--src <id の頭>]
  --src <頭> … id がその頭の所から出る相性だけを作り直す（表は消さない。後から所を足した時に使う）
"""
import os, sqlite3, sys, time
import numpy as np
from scipy.spatial import cKDTree

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
SRC = sys.argv[sys.argv.index("--src") + 1] if "--src" in sys.argv else None
if SRC in ARGS:
    ARGS.remove(SRC)
if not ARGS:
    sys.exit("使い方: python3 world_edges.py DB.sqlite [--src <id の頭>]")
DB = ARGS[0]
R = 6371.0
OUTDOOR_TO_ALT = {"展望・絶景", "夜景・夕日", "海・浜", "マリン", "船", "ロープウェイ・リフト", "山歩き・滝・吊り橋", "庭園・花・紅葉", "寺社",
                  "町歩き・食べ歩き", "体験（屋外）"}
AFTER_ACTIVE = {"山歩き・滝・吊り橋", "海・浜", "マリン", "体験（屋外）"}
REST = {"温泉", "銭湯・温泉", "温泉（源泉）"}


def xyz(lat, lon):
    la, lo = np.radians(lat), np.radians(lon)
    return np.c_[np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)]


def chord(km):
    return 2 * np.sin(km / R / 2)


def nearest(src_xyz, tree, k, max_km, self_index=False):
    """各点から近い k 個（max_km 以内）。self_index なら src と木が同じ並びで、自分を除く。戻り: (src 添字, 先の添字, km)"""
    out_s, out_t, out_d = [], [], []
    step = 2_000_000
    kk = k + (1 if self_index else 0)
    for i0 in range(0, len(src_xyz), step):
        d, j = tree.query(src_xyz[i0:i0 + step], k=kk, distance_upper_bound=chord(max_km), workers=4)
        d = d.reshape(len(d), -1); j = j.reshape(len(j), -1)
        rows = np.arange(i0, i0 + len(d))[:, None].repeat(d.shape[1], 1)
        ok = np.isfinite(d)
        if self_index:
            ok &= j != rows
            ok &= np.cumsum(ok, axis=1) <= k   # 距離の近い順に k 個まで
        out_s.append(rows[ok]); out_t.append(j[ok]); out_d.append(2 * R * np.arcsin(np.minimum(d[ok] / 2, 1)))
    return np.concatenate(out_s), np.concatenate(out_t), np.concatenate(out_d)


def main():
    t0 = time.time()
    c = sqlite3.connect(DB)
    c.execute("PRAGMA journal_mode=OFF"); c.execute("PRAGMA synchronous=OFF")
    rows = c.execute("SELECT id, cat, kind, wx, inout, lat, lon FROM place").fetchall()
    ids = np.array([r[0] for r in rows], dtype=object)
    cat = np.array([r[1] for r in rows], dtype=object); kind = np.array([r[2] for r in rows], dtype=object)
    wx = np.array([r[3] for r in rows], dtype=object); io = np.array([r[4] for r in rows], dtype=object)
    P = xyz(np.array([r[5] for r in rows]), np.array([r[6] for r in rows]))
    del rows
    print(f"{len(ids):,} 所を読んだ（{time.time() - t0:.0f} 秒）", flush=True)
    S = np.where(cat == "観光")[0]
    IND = S[io[S] == "屋内"]
    OUT = S[(io[S] != "屋内") & np.isin(wx[S], list(OUTDOOR_TO_ALT))]
    ACT = S[np.isin(wx[S], list(AFTER_ACTIVE))]
    RST = np.where(np.isin(kind, list(REST)) | (wx == "町歩き・食べ歩き") & (cat == "観光"))[0]
    FOOD = np.where(cat == "食事")[0]
    if SRC:   # 頭が SRC の所から出る相性だけ（先は全部の所）
        mine = np.array([str(x).startswith(SRC) for x in ids])
        c.execute("DELETE FROM edge WHERE a LIKE ? AND type != 'next'", (SRC + "%",))
    else:
        mine = np.ones(len(ids), dtype=bool)
        c.execute("DROP TABLE IF EXISTS edge")
        c.execute("CREATE TABLE edge (a TEXT, b TEXT, type TEXT, w REAL)")

    def put(src, dst, s, t, d, typ, w):
        a, b = ids[src[s]], ids[dst[t]]
        c.executemany("INSERT INTO edge VALUES (?,?,?,?)", zip(a.tolist(), b.tolist(), [typ] * len(a), np.round(w, 3).tolist()))
        c.commit()
        print(f"{typ}: {len(a):,} 本（{time.time() - t0:.0f} 秒）", flush=True)

    def own(x):
        return x[mine[x]]

    tS = cKDTree(P[S])
    if SRC:   # 元の所を木から除けないので、1 つ多く取って自分を外す
        Sm = own(S)
        d, j = tS.query(P[Sm], k=3, distance_upper_bound=chord(25), workers=4)
        ok = np.isfinite(d) & (S[np.minimum(j, len(S) - 1)] != Sm[:, None])
        ok &= np.cumsum(ok, axis=1) <= 2
        rows_ = np.arange(len(Sm))[:, None].repeat(3, 1)
        s, t, d = rows_[ok], j[ok], 2 * R * np.arcsin(np.minimum(d[ok] / 2, 1))
        put(Sm, S, s, t, d, "near", np.maximum(0.25, 0.6 * (1 - d / 25)))
    else:
        s, t, d = nearest(P[S], tS, 2, 25, self_index=True)
        put(S, S, s, t, d, "near", np.maximum(0.25, 0.6 * (1 - d / 25)))
    OUTm, ACTm, Sm = own(OUT), own(ACT), own(S)
    if len(IND) and len(OUTm):
        s, t, d = nearest(P[OUTm], cKDTree(P[IND]), 3, 30)
        put(OUTm, IND, s, t, d, "alt", 0.85 - 0.25 * d / 30)
    if len(RST) and len(ACTm):
        s, t, d = nearest(P[ACTm], cKDTree(P[RST]), 1, 25)
        put(ACTm, RST, s, t, d, "combo", np.full(len(s), 0.55))
    if len(FOOD) and len(Sm):
        s, t, d = nearest(P[Sm], cKDTree(P[FOOD]), 2, 1)
        put(Sm, FOOD, s, t, d, "combo", 0.6 - 0.3 * d)
    c.execute("CREATE INDEX IF NOT EXISTS edge_a ON edge(a)")
    c.commit()
    print(c.execute("SELECT type, count(*) FROM edge GROUP BY type").fetchall(), f"{time.time() - t0:.0f} 秒")


if __name__ == "__main__":
    main()
