#!/usr/bin/env python3
"""一般の人が入れない所を外す・印を付ける。

わけ：駅の近くの名所より先に「…ホテル宿泊客専用大浴場」のような所が「観光・屋内」に出る。かといって access の悪い観光の所を全部外すと、
外から見る名所（山・城・遺跡など）まで消えて行き過ぎる。そこで次の形にする：
  - 分けが観光で、OSM の access が private・no の所（customers〔有料の入場〕は数えない）
    - 知られている所（notable＝wikidata・wikipedia・文化財の札）は、分けによらず残して access_limited＝1
    - 知られていない所のうち、中に入って使う分け（屋内の所・USE の種類〔動物園・テーマパーク・プール・浜 など〕）は外す
    - 知られていない所のうち、外から見る分け（そのほかの観光：城・遺跡・庭園・名所・公園・洞窟・山・展望所・寺社 など）は、
      遠くから見る自然の物（山・火山・滝・奇岩）なら残して access_limited＝1、ほかは外す
  - 名前（name・name_ja・name_local）に「宿泊客専用」「宿泊者専用」がある所は、分けによらず外す
外した所は place から消し、その所に付く相性（edge）も消す。映画館・ゲームセンターなどの分けは変えない。
流す所：world_dedup.py の後（notable は前の world_dedup の値を使う）。後でもう一度 world_dedup.py を流す。
access は world_build.py が残していない札なので、<access の pbf>（world_build.py に渡した pbf を osmium tags-filter -R で
nwr/access=private,customers,no に絞った物）から読む。
使い方: python3 world_access.py <access の pbf> <DB.sqlite> [--dry]
"""
import sqlite3, sys, time
from collections import Counter
import osmium

PBF, DB = sys.argv[1], sys.argv[2]
DRY = "--dry" in sys.argv
# 入れない所は private と no だけ。customers（お客なら入れる＝有料の入場）は数えない（数えると有料の庭園や博物館まで外れる）
BAD = {"private", "no"}
GUEST = ("宿泊客専用", "宿泊者専用")
# 中に入って使う分け（屋外でも、入って遊ぶ・泳ぐ・乗る所）。屋内の所は inout で決める
USE = {"動物園", "テーマパーク", "プール・ウォーターパーク", "ミニゴルフ", "ピクニック場", "マリーナ", "ロープウェイ・リフトの駅", "浜"}
# 遠くから見る自然の物は、知られていなくても残す（例：access=no で wikidata の無い火山の頂）
NATURAL_VIEW = {"山", "火山", "滝", "奇岩"}


class H(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.ids = {}

    def _t(self, k, o):
        a = o.tags.get("access")
        if a in BAD and "name" in o.tags:
            self.ids[f"osm:{k}{o.id}"] = a

    def node(self, n):
        self._t("n", n)

    def way(self, w):
        self._t("w", w)

    def relation(self, r):
        self._t("r", r)


def use_kind(kind, inout):
    return inout == "屋内" or kind in USE


def main():
    t0 = time.time()
    h = H()
    h.apply_file(PBF)
    print(f"access が private・no の名前のある物 {len(h.ids):,}（{time.time() - t0:.0f} 秒）", flush=True)
    c = sqlite3.connect(DB)
    if "access_limited" not in [r[1] for r in c.execute("PRAGMA table_info(place)")]:
        c.execute("ALTER TABLE place ADD COLUMN access_limited INTEGER")
    ids = list(h.ids)
    rows = []
    for a in range(0, len(ids), 900):
        part = ids[a:a + 900]
        rows += c.execute(f"SELECT id, name, cat, kind, inout, notable, country FROM place WHERE cat='観光' AND id IN ({','.join('?' * len(part))})", part).fetchall()
    like = " OR ".join(f"{col} LIKE '%{g}%'" for col in ("name", "name_ja", "name_local") for g in GUEST)
    guest = c.execute(f"SELECT id, name, cat, kind, inout, notable, country FROM place WHERE {like}").fetchall()
    drop, limited, st = {}, {}, Counter()
    for i, name, cat, kind, io, nt, cc in rows:
        if nt:   # 知られている所は分けによらず残す（名前で結ぶ時に「見つからない」を防ぐ）
            limited[i] = (name, kind, cc); st["access：知られている所（残す・印）"] += 1
        elif use_kind(kind, io):
            drop[i] = (name, cat, kind, nt, cc); st[f"access：中に入って使う分けの知られていない所（外す）"] += 1
        elif kind in NATURAL_VIEW:
            limited[i] = (name, kind, cc); st["access：遠くから見る自然の物（残す・印）"] += 1
        else:
            drop[i] = (name, cat, kind, nt, cc); st["access：外から見る知られていない所（外す）"] += 1
    for i, name, cat, kind, io, nt, cc in guest:
        if i in drop:
            continue
        limited.pop(i, None)
        drop[i] = (name, cat, kind, nt, cc); st["宿泊客専用・宿泊者専用の名前（外す）"] += 1
    print(f"外す所 {len(drop):,}・印を付けて残す所 {len(limited):,}（日本 {sum(1 for v in limited.values() if v[2] == 'JP')}）", dict(st), flush=True)
    print("外す所の分け・種類（多い順）:", Counter(f"{v[1]}・{v[2]}" for v in drop.values()).most_common(20), flush=True)
    print("残す所の種類（多い順）:", Counter(v[1] for v in limited.values()).most_common(15), flush=True)
    print("残す日本の所:", [v[0] for v in limited.values() if v[2] == "JP"][:30], flush=True)
    if DRY:
        return
    c.execute("UPDATE place SET access_limited=NULL WHERE access_limited IS NOT NULL")
    c.executemany("UPDATE place SET access_limited=1 WHERE id=?", [(i,) for i in limited])
    c.execute("CREATE TEMP TABLE d (id TEXT PRIMARY KEY)")
    c.executemany("INSERT INTO d VALUES (?)", [(i,) for i in drop])
    ne = c.execute("DELETE FROM edge WHERE a IN (SELECT id FROM d) OR b IN (SELECT id FROM d)").rowcount
    npl = c.execute("DELETE FROM place WHERE id IN (SELECT id FROM d)").rowcount
    c.commit()
    print(f"消した：所 {npl:,}・相性 {ne:,}・印 {len(limited):,}（{time.time() - t0:.0f} 秒）", flush=True)


if __name__ == "__main__":
    main()
