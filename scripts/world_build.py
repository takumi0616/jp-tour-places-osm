#!/usr/bin/env python3
"""世界中版の所の DB を作る。

入力: IN.pbf（planet から観光・食事・宿・買い物などを切り出し、日本の囲みで切った物。extract.sh を参照）
出力: OUT.sqlite の place 表（名前のある所だけ）
  id（osm:n123 / osm:w123 / osm:r123）・name（日本語→英語→現地語）・name_ja・name_en・name_local・cat（観光・食事・宿・買い物）・
  kind（物の種類）・wx（天気の弱さの組の名前）・inout（屋内・屋外・半屋外）・lat・lon・
  s・w・n・e（面の囲み。点は null）・r_m（中心から囲みの角までの半径 m）・osm_key・osm_val・tags（使う札だけの JSON）
使い方: python3 world_build.py IN.pbf OUT.sqlite
"""
import json, math, os, sqlite3, sys, time
import osmium

if len(sys.argv) < 3:
    sys.exit("使い方: python3 world_build.py IN.pbf OUT.sqlite")
IN, OUT = sys.argv[1], sys.argv[2]

# OSM の札 → (cat, kind, wx, inout)。wx は天気に弱い所の組の名前（天気の層で使う）
T = {
    ("tourism", "attraction"): ("観光", "名所", "町歩き・食べ歩き", "屋外"),
    ("tourism", "viewpoint"): ("観光", "展望所", "展望・絶景", "屋外"),
    ("tourism", "museum"): ("観光", "博物館", "屋内", "屋内"),
    ("tourism", "gallery"): ("観光", "美術館・画廊", "屋内", "屋内"),
    ("tourism", "zoo"): ("観光", "動物園", "体験（屋外）", "屋外"),
    ("tourism", "aquarium"): ("観光", "水族館", "屋内", "屋内"),
    ("tourism", "theme_park"): ("観光", "テーマパーク", "体験（屋外）", "屋外"),
    ("tourism", "artwork"): ("観光", "芸術作品", "町歩き・食べ歩き", "屋外"),
    ("tourism", "picnic_site"): ("観光", "ピクニック場", "庭園・花・紅葉", "屋外"),
    ("tourism", "camp_site"): ("宿", "キャンプ場", "体験（屋外）", "屋外"),
    ("tourism", "caravan_site"): ("宿", "キャンプ場", "体験（屋外）", "屋外"),
    ("tourism", "wine_cellar"): ("観光", "ワイナリー", "屋内", "屋内"),
    ("tourism", "hotel"): ("宿", "ホテル", "宿", "屋内"),
    ("tourism", "hostel"): ("宿", "ホステル", "宿", "屋内"),
    ("tourism", "guest_house"): ("宿", "民宿・ゲストハウス", "宿", "屋内"),
    ("tourism", "motel"): ("宿", "モーテル", "宿", "屋内"),
    ("tourism", "apartment"): ("宿", "貸し部屋", "宿", "屋内"),
    ("tourism", "chalet"): ("宿", "貸し別荘", "宿", "屋内"),
    ("tourism", "alpine_hut"): ("宿", "山小屋", "宿", "屋内"),
    ("tourism", "wilderness_hut"): ("宿", "山小屋", "宿", "屋内"),
    ("historic", "castle"): ("観光", "城", "町歩き・食べ歩き", "屋外"),
    ("historic", "palace"): ("観光", "宮殿", "町歩き・食べ歩き", "半屋外"),
    ("historic", "fort"): ("観光", "砦", "町歩き・食べ歩き", "屋外"),
    ("historic", "ruins"): ("観光", "遺跡", "町歩き・食べ歩き", "屋外"),
    ("historic", "archaeological_site"): ("観光", "遺跡", "町歩き・食べ歩き", "屋外"),
    ("historic", "monument"): ("観光", "記念碑", "町歩き・食べ歩き", "屋外"),
    ("historic", "memorial"): ("観光", "記念碑", "町歩き・食べ歩き", "屋外"),
    ("historic", "manor"): ("観光", "歴史的建物", "町歩き・食べ歩き", "半屋外"),
    ("historic", "building"): ("観光", "歴史的建物", "町歩き・食べ歩き", "半屋外"),
    ("historic", "house"): ("観光", "歴史的建物", "町歩き・食べ歩き", "半屋外"),
    ("historic", "church"): ("観光", "寺社・教会", "寺社", "半屋外"),
    ("historic", "temple"): ("観光", "寺社・教会", "寺社", "半屋外"),
    ("historic", "city_gate"): ("観光", "門", "町歩き・食べ歩き", "屋外"),
    ("historic", "ship"): ("観光", "船（展示）", "町歩き・食べ歩き", "屋外"),
    ("historic", "battlefield"): ("観光", "古戦場", "町歩き・食べ歩き", "屋外"),
    ("historic", "tomb"): ("観光", "墓所", "寺社", "屋外"),
    ("amenity", "restaurant"): ("食事", "レストラン", "屋内", "屋内"),
    ("amenity", "cafe"): ("食事", "カフェ", "屋内", "屋内"),
    ("amenity", "fast_food"): ("食事", "軽食", "屋内", "屋内"),
    ("amenity", "food_court"): ("食事", "フードコート", "屋内", "屋内"),
    ("amenity", "ice_cream"): ("食事", "甘味", "屋内", "屋内"),
    ("amenity", "bar"): ("食事", "酒場", "屋内", "屋内"),
    ("amenity", "pub"): ("食事", "酒場", "屋内", "屋内"),
    ("amenity", "biergarten"): ("食事", "ビアガーデン", "町歩き・食べ歩き", "屋外"),
    ("amenity", "marketplace"): ("買い物", "市場", "町歩き・食べ歩き", "半屋外"),
    ("amenity", "place_of_worship"): ("観光", "寺社・教会", "寺社", "半屋外"),
    ("amenity", "theatre"): ("観光", "劇場", "屋内", "屋内"),
    ("amenity", "arts_centre"): ("観光", "文化施設", "屋内", "屋内"),
    ("amenity", "public_bath"): ("観光", "銭湯・温泉", "温泉", "屋内"),
    ("amenity", "casino"): ("観光", "カジノ", "屋内", "屋内"),
    ("amenity", "cinema"): ("観光", "映画館", "屋内", "屋内"),
    ("leisure", "park"): ("観光", "公園", "庭園・花・紅葉", "屋外"),
    ("leisure", "garden"): ("観光", "庭園", "庭園・花・紅葉", "屋外"),
    ("leisure", "nature_reserve"): ("観光", "自然保護区", "山歩き・滝・吊り橋", "屋外"),
    ("leisure", "water_park"): ("観光", "プール・ウォーターパーク", "マリン", "屋外"),
    ("leisure", "beach_resort"): ("観光", "浜", "海・浜", "屋外"),
    ("leisure", "marina"): ("観光", "マリーナ", "船", "屋外"),
    ("leisure", "resort"): ("宿", "リゾート", "宿", "半屋外"),
    ("leisure", "amusement_arcade"): ("観光", "ゲームセンター", "屋内", "屋内"),
    ("leisure", "miniature_golf"): ("観光", "ミニゴルフ", "体験（屋外）", "屋外"),
    ("natural", "peak"): ("観光", "山", "山歩き・滝・吊り橋", "屋外"),
    ("natural", "volcano"): ("観光", "火山", "山歩き・滝・吊り橋", "屋外"),
    ("natural", "beach"): ("観光", "浜", "海・浜", "屋外"),
    ("natural", "cave_entrance"): ("観光", "洞窟", "屋内", "半屋外"),
    ("natural", "hot_spring"): ("観光", "温泉（源泉）", "温泉", "屋外"),
    ("natural", "geyser"): ("観光", "間欠泉", "展望・絶景", "屋外"),
    ("natural", "arch"): ("観光", "奇岩", "展望・絶景", "屋外"),
    ("waterway", "waterfall"): ("観光", "滝", "山歩き・滝・吊り橋", "屋外"),
    ("boundary", "national_park"): ("観光", "国立公園", "山歩き・滝・吊り橋", "屋外"),
    ("man_made", "lighthouse"): ("観光", "灯台", "展望・絶景", "屋外"),
    ("aerialway", "station"): ("観光", "ロープウェイ・リフトの駅", "ロープウェイ・リフト", "屋外"),
}
SHOP = {"mall": ("商業施設", "屋内"), "department_store": ("百貨店", "屋内"), "gift": ("みやげ", "屋内"), "souvenir": ("みやげ", "屋内"),
        "supermarket": ("スーパー", "屋内"), "convenience": ("コンビニ", "屋内"), "bakery": ("パン屋", "屋内"), "confectionery": ("菓子", "屋内"),
        "pastry": ("菓子", "屋内"), "wine": ("酒", "屋内"), "alcohol": ("酒", "屋内"), "clothes": ("服", "屋内"), "books": ("本屋", "屋内"),
        "craft": ("工芸", "屋内"), "art": ("美術品", "屋内"), "farm": ("直売所", "屋内"), "tea": ("茶", "屋内"), "coffee": ("コーヒー豆", "屋内")}
SKIP = {("historic", "boundary_stone"), ("historic", "milestone"), ("historic", "wayside_cross"), ("historic", "wayside_shrine"),
        ("historic", "stone"), ("historic", "yes"), ("historic", "district"), ("historic", "aircraft"), ("historic", "cannon"),
        ("tourism", "information"), ("tourism", "yes"), ("shop", "vacant"), ("shop", "yes")}
ORDER = ["tourism", "historic", "natural", "waterway", "leisure", "amenity", "man_made", "aerialway", "boundary", "shop"]
KEEP_TAGS = ("opening_hours", "wikidata", "wikipedia", "website", "cuisine", "stars", "heritage", "fee", "religion", "bath:type", "brand",
             "memorial", "addr:country", "ele", "capacity", "reservation", "wheelchair", "indoor")


def classify(tags):
    for k in ORDER:
        v = tags.get(k)
        if not v:
            continue
        if (k, v) in SKIP or (k == "historic" and tags.get("memorial") in ("stolperstein", "plaque", "blue_plaque", "bench")):
            return None
        if (k, v) in T:
            cat, kind, wx, io = T[(k, v)]
            if k == "amenity" and v == "public_bath" and tags.get("bath:type") == "onsen":
                kind = "温泉"
            if k == "amenity" and v == "place_of_worship":
                kind = {"shinto": "神社", "buddhist": "寺", "christian": "教会", "muslim": "モスク", "hindu": "ヒンドゥー寺院"}.get(tags.get("religion"), "寺社・教会")
            return cat, kind, wx, io, k, v
        if k == "shop":
            kind, io = SHOP.get(v, ("店（" + v + "）", "屋内"))
            return "買い物", kind, "屋内", io, k, v
        if k == "historic":
            return "観光", "史跡", "町歩き・食べ歩き", "屋外", k, v
        if k == "tourism":
            return "観光", "名所", "町歩き・食べ歩き", "屋外", k, v
    return None


def names(tags):
    ja, en, loc = tags.get("name:ja"), tags.get("name:en"), tags.get("name")
    nm = ja or en or loc
    return (nm, ja, en, loc) if nm else None


class H(osmium.SimpleHandler):
    def __init__(self, db):
        super().__init__()
        self.db, self.rows, self.n, self.t0 = db, [], 0, time.time()

    def put(self, oid, tags, lat, lon, box):
        c = classify(tags)
        nm = names(tags) if c else None
        if not nm:
            return
        cat, kind, wx, io, k, v = c
        s = w = n = e = r = None
        if box:
            s, w, n, e = box
            r = round(math.hypot((n - s) * 55600, (e - w) * 55600 * math.cos(math.radians(lat))))
        tg = {x: tags[x] for x in KEEP_TAGS if x in tags}
        self.rows.append((oid, nm[0], nm[1], nm[2], nm[3], cat, kind, wx, io, round(lat, 6), round(lon, 6), s, w, n, e, r, k, v,
                          json.dumps(tg, ensure_ascii=False) if tg else None))
        if len(self.rows) >= 50000:
            self.flush()

    def flush(self):
        self.db.executemany("INSERT OR REPLACE INTO place VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", self.rows)
        self.db.commit()
        self.n += len(self.rows); self.rows = []
        print(f"{time.strftime('%H:%M:%S')} {self.n:,} 所（{time.time() - self.t0:.0f} 秒）", flush=True)

    def node(self, o):
        if o.tags and o.location.valid():
            self.put(f"osm:n{o.id}", dict(o.tags), o.location.lat, o.location.lon, None)

    def way(self, o):
        if not o.tags or len(o.nodes) < 2:
            return
        la = [nd.lat for nd in o.nodes if nd.location.valid()]; lo = [nd.lon for nd in o.nodes if nd.location.valid()]
        if not la:
            return
        self.put(f"osm:w{o.id}", dict(o.tags), sum(la) / len(la), sum(lo) / len(lo), (min(la), min(lo), max(la), max(lo)))

    def area(self, a):
        if a.from_way():   # 閉じた道は way() で済んでいる
            return
        la, lo = [], []
        try:
            for ring in a.outer_rings():
                for nd in ring:
                    la.append(nd.lat); lo.append(nd.lon)
        except Exception:
            return
        if la:
            self.put(f"osm:r{a.orig_id()}", dict(a.tags), sum(la) / len(la), sum(lo) / len(lo), (min(la), min(lo), max(la), max(lo)))


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    db = sqlite3.connect(OUT)
    db.execute("PRAGMA journal_mode=OFF"); db.execute("PRAGMA synchronous=OFF")
    db.execute("""CREATE TABLE IF NOT EXISTS place (id TEXT PRIMARY KEY, name TEXT, name_ja TEXT, name_en TEXT, name_local TEXT, cat TEXT, kind TEXT,
                  wx TEXT, inout TEXT, lat REAL, lon REAL, s REAL, w REAL, n REAL, e REAL, r_m INTEGER, osm_key TEXT, osm_val TEXT, tags TEXT)""")
    h = H(db)
    # 道の点の位置は、切り出した小さな pbf の中で引く（ディスクの索引・メモリを食わない）
    idx = os.path.join(os.path.dirname(OUT), "nodes.idx")
    h.apply_file(IN, locations=True, idx=f"sparse_file_array,{idx}")
    h.flush()
    db.execute("CREATE INDEX IF NOT EXISTS place_ll ON place(lat, lon)")
    db.execute("CREATE INDEX IF NOT EXISTS place_cat ON place(cat, kind)")
    db.commit()
    for row in db.execute("SELECT cat, count(*) FROM place GROUP BY cat"):
        print(row)
    os.remove(idx)


if __name__ == "__main__":
    main()
