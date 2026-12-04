#!/usr/bin/env python3
"""公開用の網（tournet/2 の形・日本だけ）を区画のファイルに書く。
元：world_build.py → world_country.py → jp_only.py → world_edges.py → world_dedup.py → world_access.py → world_dedup.py → world_fame.py で作った DB。
出力: OUT/<版>/manifest.json・tiles/<区画>.sqlite（places・places_rtree・edges）
環境変数: PLANET_DATE（必須。planet のデータの日付＝pbf の頭の osmosis_replication_timestamp の日。run_pub.sh が入れる）
          PLANET_SOURCE（任意。既定 "OpenStreetMap planet"）
          BUILD_REPO（任意。既定 https://github.com/takumi0616/jp-tour-places-osm）・BUILD_COMMIT（任意。既定は台本のある git の commit。手を加えたままなら -dirty）
          PLANET_DATE と PLANET_SOURCE は、opening_hours のある所の osm_src にも書かれる（区画のファイルの中身が変わる）
使い方: python3 world_export_pub.py <版> <DB.sqlite> <出力の親>
"""
import hashlib, json, os, sqlite3, subprocess, sys, time, datetime

if len(sys.argv) < 4 or not os.environ.get("PLANET_DATE"):
    sys.exit("使い方: PLANET_DATE=YYYY-MM-DD python3 world_export_pub.py <版> <DB.sqlite> <出力の親>")
VER, DB, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
MAXN = 60000
JST = datetime.timezone(datetime.timedelta(hours=9))
PLANET = {"source": os.environ.get("PLANET_SOURCE", "OpenStreetMap planet"), "data_date": os.environ.get("PLANET_DATE")}
SCRIPTS = ["world_build.py", "world_country.py", "jp_only.py", "world_edges.py", "world_dedup.py", "world_access.py", "world_fame.py",
           "world_export_pub.py", "../run_pub.sh", "../extract.sh", "../world_expr.txt"]


REPO = os.environ.get("BUILD_REPO", "https://github.com/takumi0616/jp-tour-places-osm")


def git_commit():
    """台本のある git の commit（手を加えたままなら末尾に -dirty）。git でなければ None"""
    if os.environ.get("BUILD_COMMIT"):
        return os.environ["BUILD_COMMIT"]
    here = os.path.dirname(os.path.abspath(__file__))
    try:
        h = subprocess.run(["git", "-C", here, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "-C", here, "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    return h + ("-dirty" if dirty else "")


def split(c):
    """四分木で区画を割り、place.tile に区画の名を入れる。戻り: [(key, s, w, n, e, 数)]"""
    import numpy as np
    rows = c.execute("SELECT rowid, lat, lon FROM place").fetchall()
    rid = np.array([r[0] for r in rows]); lat = np.array([r[1] for r in rows]); lon = np.array([r[2] for r in rows])
    del rows
    out, tile = [], np.empty(len(rid), dtype=object)
    stack = [(f"t{i}{j}", -90 + 45 * j, -180 + 45 * i, -45 + 45 * j, -135 + 45 * i,
              np.where((lat >= -90 + 45 * j) & (lat < -45 + 45 * j + (1e-9 if j == 3 else 0)) & (lon >= -180 + 45 * i) & (lon < -135 + 45 * i + (1e-9 if i == 7 else 0)))[0])
             for i in range(8) for j in range(4)]
    while stack:
        k, s, w, n, e, m = stack.pop()
        if len(m) == 0:
            continue
        if len(m) <= MAXN or n - s < 0.02:
            out.append((k, s, w, n, e, len(m))); tile[m] = k; continue
        ms, mw = (s + n) / 2, (w + e) / 2
        up, rt = lat[m] >= ms, lon[m] >= mw
        stack += [(k + "0", ms, w, n, mw, m[up & ~rt]), (k + "1", ms, mw, n, e, m[up & rt]), (k + "2", s, w, ms, mw, m[~up & ~rt]), (k + "3", s, mw, ms, e, m[~up & rt])]
    cols = [r[1] for r in c.execute("PRAGMA table_info(place)")]
    if "tile" not in cols:
        c.execute("ALTER TABLE place ADD COLUMN tile TEXT")
    c.executemany("UPDATE place SET tile=? WHERE rowid=?", zip(tile.tolist(), rid.tolist()))
    c.execute("CREATE INDEX IF NOT EXISTS place_tile ON place(tile)")
    c.commit()
    return out


def has_kana(t):
    return any("\u3040" <= ch <= "\u30ff" for ch in t or "")


def pick_name(ja, en, loc, country):
    """日本語の名前 → 日本の所・かなの入った現地の名前 → 英語 → 現地の言葉"""
    if ja:
        return ja
    if loc and (country == "JP" or has_kana(loc)):
        return loc
    return en or loc



def write_sqlite(path, prow, erow):
    """区画ごとの sqlite（places・edges・空間の索引 places_rtree）"""
    t = sqlite3.connect(path)
    t.execute("PRAGMA journal_mode=OFF"); t.execute("PRAGMA synchronous=OFF")
    t.execute("""CREATE TABLE places (rid INTEGER PRIMARY KEY, id TEXT UNIQUE, name TEXT, name_local TEXT, name_ja TEXT, name_en TEXT, cat TEXT, kind TEXT,
                 inout TEXT, lat REAL, lon REAL, conf REAL, country TEXT, region TEXT, ext_s REAL, ext_w REAL, ext_n REAL, ext_e REAL, r_m INTEGER,
                 osm_hours TEXT, osm_src TEXT, same_as TEXT, notable INTEGER, wikidata TEXT, heritage TEXT, fame INTEGER, name_langs INTEGER, wp_langs INTEGER,
                 heritage_lv INTEGER, access_limited INTEGER)""")
    t.execute("CREATE VIRTUAL TABLE places_rtree USING rtree(rid, min_lat, max_lat, min_lon, max_lon)")
    t.execute("CREATE TABLE edges (a TEXT, b TEXT, type TEXT, w REAL)")
    rows, rt = [], []
    for i, p in enumerate(prow, 1):
        x = p["extent"] or {}
        rows.append((i, p["id"], p["name"], p["name_local"], p["name_ja"], p["name_en"], p["cat"], p["kind"], p["inout"], p["lat"], p["lon"], p["conf"],
                     p["country"], p["region"], x.get("s"), x.get("w"), x.get("n"), x.get("e"), x.get("r_m"), p["osm_hours"],
                     json.dumps(p["osm_src"], ensure_ascii=False) if p["osm_src"] else None,
                     p["same_as"], p["notable"], p["wikidata"], p["heritage"], p["fame"], p["name_langs"], p["wp_langs"], p["heritage_lv"], p["access_limited"]))
        rt.append((i, x.get("s", p["lat"]), x.get("n", p["lat"]), x.get("w", p["lon"]), x.get("e", p["lon"])))
    t.executemany("INSERT INTO places VALUES (" + ",".join("?" * 30) + ")", rows)
    t.executemany("INSERT INTO places_rtree VALUES (?,?,?,?,?)", rt)
    t.executemany("INSERT INTO edges VALUES (?,?,?,?)", erow)
    t.execute("CREATE INDEX places_cat ON places(cat, kind)")
    t.execute("CREATE INDEX places_same ON places(same_as)"); t.execute("CREATE INDEX places_fame ON places(cat, fame)")
    t.execute("CREATE INDEX places_acc ON places(access_limited) WHERE access_limited = 1")
    t.execute("CREATE INDEX edges_a ON edges(a)"); t.execute("CREATE INDEX edges_b ON edges(b)")
    t.commit(); t.execute("VACUUM"); t.close()


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    t0 = time.time()
    c = sqlite3.connect(DB)
    d = os.path.join(OUT, VER); td = os.path.join(d, "tiles")
    os.makedirs(td, exist_ok=False)
    c.execute("PRAGMA journal_mode=OFF"); c.execute("PRAGMA synchronous=OFF")
    cells = split(c)
    print(f"区画 {len(cells)}（{time.time() - t0:.0f} 秒）", flush=True)
    tiles, np_, ne_ = [], 0, 0
    for k, s, w, n, e, cnt in sorted(cells):
        sf = os.path.join(td, f"{k}.sqlite")
        ids, cc, prow = [], {}, []
        for (pid, name, ja, en, loc, cat, kind, io, la, lo, ps, pw, pn, pe, r, tags, country, same, notable, wd, her, nl, wpl, hlv, fame, acc) in c.execute(
                """SELECT id, name, name_ja, name_en, name_local, cat, kind, inout, lat, lon, s, w, n, e, r_m, tags, country,
                          same_as, notable, wikidata, heritage, name_langs, wp_langs, heritage_lv, fame, access_limited FROM place WHERE tile=? ORDER BY id""", (k,)):
            tg = json.loads(tags) if tags else {}
            oh = tg.get("opening_hours")
            osrc = dict(PLANET, osm_id=pid.replace("osm:n", "node/").replace("osm:w", "way/").replace("osm:r", "relation/")) if oh else None
            prow.append({"id": pid, "name": pick_name(ja, en, loc, country or "JP"), "name_local": loc, "name_ja": ja, "name_en": en, "cat": cat, "kind": kind, "inout": io,
                         "lat": la, "lon": lo, "conf": 0.9, "country": country or "JP", "region": k,
                         "extent": {"s": ps, "w": pw, "n": pn, "e": pe, "r_m": r} if ps is not None else None, "osm_hours": oh, "osm_src": osrc,
                         "same_as": same, "notable": notable or 0, "wikidata": wd, "heritage": her, "fame": fame or 0, "name_langs": nl or 0, "wp_langs": wpl or 0,
                         "heritage_lv": hlv, "access_limited": acc or 0})
            ids.append(pid); cc[country or "JP"] = cc.get(country or "JP", 0) + 1
        erow = []
        for i0 in range(0, len(ids), 5000):
            q = ids[i0:i0 + 5000]
            erow += c.execute(f"SELECT a, b, type, w FROM edge WHERE a IN ({','.join('?' * len(q))})", q).fetchall()
        write_sqlite(sf, prow, erow)
        tiles.append({"key": k, "bbox": {"s": s, "w": w, "n": n, "e": e}, "countries": cc, "places": {"n": len(ids)}, "edges": {"n": len(erow)},
                      "sqlite": {"file": f"tiles/{k}.sqlite", "sha256": sha(sf), "bytes": os.path.getsize(sf)}})
        np_ += len(ids); ne_ += len(erow)
    here = os.path.dirname(os.path.abspath(__file__))
    scripts = {x.replace("../", ""): sha(os.path.join(here, x))[:12] for x in SCRIPTS if os.path.exists(os.path.join(here, x))}
    man = {"format": "tournet/2", "variant": "pub", "version": VER, "made_at": datetime.datetime.now(JST).isoformat(timespec="seconds"),
           "scope": "日本だけ（country が JP。国の札の無い所は北緯 20〜46 度・東経 122〜154 度の囲み）",
           "script": {"path": "scripts/world_export_pub.py", "sha256_12": scripts.get("world_export_pub.py")},
           "build": {"repo": REPO, "commit": git_commit(), "planet": PLANET, "scripts_sha256_12": scripts,
                     "steps": "OSM planet → osmium tags-filter（world_expr.txt）→ osmium extract（北緯 20〜46・東経 122〜154）→ world_build.py（所）→ world_country.py（国）→ jp_only.py（日本だけ）→ world_edges.py（相性）→ world_dedup.py → world_access.py（入れない所）→ world_dedup.py（同じ所）→ world_fame.py（強さ）→ world_export_pub.py。台本は extract.sh・run_pub.sh"
                     },
           "counts": {"places": np_, "edges": ne_, "tiles": len(tiles)},
           "tiles": tiles,
           "files": {"tiles/*.sqlite": {"from": ["OpenStreetMap（ODbL 1.0）", "決まり（OSM の種類から当てた屋内外・相性）"]}},
           "sources": {"osm": {"fields": ["id", "name", "name_local", "name_ja", "name_en", "cat", "kind", "lat", "lon", "extent", "osm_hours", "osm_src", "country", "access_limited"],
                               **PLANET, "license": "ODbL 1.0", "attribution": "© OpenStreetMap contributors",
                               "attribution_rule": "OSM の列を使った所には「© OpenStreetMap contributors」を出す"},
                       "osm_tags": {"fields": ["notable", "wikidata", "heritage", "fame", "name_langs", "wp_langs", "heritage_lv"],
                                    "note": "OSM の札から数えた物（wikidata の id は Wikidata＝CC0 を指す）"},
                       "rule": {"fields": ["inout", "conf（0.9 の 1 つだけ）", "same_as", "edges(near・alt・combo)"], "note": "OSM の種類と位置から決まりで当てた（屋内外は推定）"}},
           "fields": {"places": ["id", "name", "name_local", "name_ja", "name_en", "cat", "kind", "inout", "lat", "lon", "conf", "country", "region", "extent",
                                 "osm_hours", "osm_src", "same_as", "notable", "wikidata", "heritage", "fame", "name_langs", "wp_langs", "heritage_lv", "access_limited"],
                      "edges": ["a", "b", "type", "w"]},
           "edge_types": {"near": "近い観光の所", "alt": "天気が悪い時の屋内の観光の代わり", "combo": "組み合わせると良い（体を動かした後の温泉・町歩き／観光の所の近くの食事）"},
           "name_rule": "name は name:ja → 日本の所とかなの入った名前は OSM の name のまま → name:en → name（現地の言葉）の順。name_ja は OSM の name:ja だけ",
           "conf": "0.9＝OSM のその所そのものの点（公開用の網は全部 0.9）",
           "same_as": "同じ所の組では、代表の 1 つが null、ほかは代表の id。OSM の所だけでまとめた（world_dedup.py の決まり）。edges は代表の id につなぎ直してある",
           "access_limited": "1＝OSM の access が private・no で、中に入れない所（外から見る名所など）。0＝ふつうの所",
           "w": "所どうしの相性の強さ（0〜1）。天気は掛けていない",
           "tile_rule": f"緯度経度の四分木。1 区画 {MAXN:,} 所までに割る。相性は a の側の区画のファイルに入る（b は別の区画のことがある）",
           "cat_values": ["観光", "食事", "宿", "買い物"], "inout_values": ["屋内", "屋外", "半屋外"],
           "license": {"data": "ODbL 1.0（https://opendatacommons.org/licenses/odbl/1-0/）・© OpenStreetMap contributors", "code": "MIT"}}
    json.dump(man, open(os.path.join(d, "manifest.json"), "w"), ensure_ascii=False, indent=1)
    print(f"所 {np_:,}・相性 {ne_:,}・区画 {len(tiles)}・sqlite 最大 {max(t['sqlite']['bytes'] for t in tiles) / 1e6:.1f}MB（{time.time() - t0:.0f} 秒）")


if __name__ == "__main__":
    main()
