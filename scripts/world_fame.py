#!/usr/bin/env python3
"""世界中版の所に「知られている度合いの強さ」の素を付ける。

手元の pbf（world_build.py に渡した物と同じ）だけを読む（外からは取らない）。place に次の欄を入れる:
  name_langs … OSM の name:xx（言葉ごとの名前）の数。世界で知られた所ほど多くの言葉の名前が付く（浅草寺・ルーヴルなど）
  wp_langs   … wikipedia・wikipedia:xx の札の数
  heritage_lv… heritage の札の数字（OSM の決まり：1＝世界遺産・2＝国・3 以下＝地域。国ごとに違う所がある）
  fame       … 目安の 1 つの数＝name_langs + 3 × wp_langs + （heritage 1 なら 10・2 なら 5・3 なら 2）
使い方: python3 world_fame.py IN.pbf DB.sqlite [--agg-only]
"""
import re, sqlite3, sys, time
import osmium

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
if len(ARGS) < 2:
    sys.exit("使い方: python3 world_fame.py IN.pbf DB.sqlite [--agg-only]")
IN, DB = ARGS[0], ARGS[1]
LANG = re.compile(r"^name:[a-z]{2,3}(-[A-Za-z]+)?$")


class H(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.v = {}

    def put(self, oid, tags):
        nl = sum(1 for t in tags if LANG.match(t.k))
        wp = sum(1 for t in tags if t.k == "wikipedia" or t.k.startswith("wikipedia:"))
        h = tags.get("heritage")
        lv = int(h) if h and h.isdigit() else None
        if nl or wp or lv:
            self.v[oid] = (nl, wp, lv)

    def node(self, o):
        if o.tags:
            self.put(f"osm:n{o.id}", o.tags)

    def way(self, o):
        if o.tags:
            self.put(f"osm:w{o.id}", o.tags)

    def relation(self, o):
        if o.tags:
            self.put(f"osm:r{o.id}", o.tags)


def agg(c):
    """同じ所の組では、代表に組の中の一番大きい値を持たせる（組ごとにまとめてから代表だけを直す）"""
    c.execute("DROP TABLE IF EXISTS temp.agg")
    c.execute("""CREATE TEMP TABLE agg AS SELECT same_as AS id, max(fame) AS f, max(name_langs) AS nl, max(wp_langs) AS wp, min(heritage_lv) AS hl
                 FROM place WHERE same_as IS NOT NULL GROUP BY same_as""")
    c.execute("CREATE UNIQUE INDEX temp.agg_id ON agg(id)")
    c.execute("""UPDATE place SET fame=max(fame, (SELECT f FROM agg WHERE agg.id=place.id)), name_langs=max(name_langs, (SELECT nl FROM agg WHERE agg.id=place.id)),
                 wp_langs=max(wp_langs, (SELECT wp FROM agg WHERE agg.id=place.id)),
                 heritage_lv=coalesce(min(heritage_lv, (SELECT hl FROM agg WHERE agg.id=place.id)), heritage_lv, (SELECT hl FROM agg WHERE agg.id=place.id))
                 WHERE id IN (SELECT id FROM agg)""")
    c.commit()


def main():
    t0 = time.time()
    h = H()
    h.apply_file(IN)
    print(f"札のある物 {len(h.v):,}（{time.time() - t0:.0f} 秒）", flush=True)
    c = sqlite3.connect(DB)
    c.execute("PRAGMA journal_mode=OFF"); c.execute("PRAGMA synchronous=OFF")
    cols = [r[1] for r in c.execute("PRAGMA table_info(place)")]
    for col in ("name_langs", "wp_langs", "heritage_lv", "fame"):
        if col not in cols:
            c.execute(f"ALTER TABLE place ADD COLUMN {col} INTEGER")
    c.execute("UPDATE place SET name_langs=0, wp_langs=0, heritage_lv=NULL, fame=0")
    rows = []
    for oid, (nl, wp, lv) in h.v.items():
        fame = nl + 3 * wp + {1: 10, 2: 5, 3: 2}.get(lv, 0)
        rows.append((nl, wp, lv, fame, oid))
    c.executemany("UPDATE place SET name_langs=?, wp_langs=?, heritage_lv=?, fame=? WHERE id=?", rows)
    c.commit()
    agg(c)
    print(c.execute("SELECT count(*), sum(fame>0), sum(fame>=10), sum(fame>=30) FROM place").fetchone(), f"（{time.time() - t0:.0f} 秒）")


if __name__ == "__main__":
    if "--agg-only" in sys.argv:   # 組の値を寄せるだけ（札の読み直しはしない）
        cc = sqlite3.connect(DB); cc.execute("PRAGMA journal_mode=OFF"); cc.execute("PRAGMA synchronous=OFF"); agg(cc)
        print(cc.execute("SELECT count(*), sum(fame>0), sum(fame>=10), sum(fame>=30) FROM place").fetchone())
    else:
        main()
