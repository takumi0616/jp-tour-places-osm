# 日本の観光の所の網（tournet/2・公開版）を OSM から作る台本

ODbL 4.6 に沿って、網の作り方（台本と planet の版）を公開する置き場です。

[English](README.en.md)

OpenStreetMap（OSM）のデータだけから、日本の観光・食事・宿・買い物の所（places）と、所どうしの相性（edges）を作り、
区画ごとの SQLite に書き出す台本です。ほかのデータは読みません。

- データ: **この網は ODbL 1.0。© OpenStreetMap contributors**（[DATA_LICENSE.md](DATA_LICENSE.md)・https://opendatacommons.org/licenses/odbl/1-0/ ）
- 台本: MIT ライセンス（[LICENSE](LICENSE)）

## 元にする planet

| 項目 | 値 |
|---|---|
| ファイル | `planet-260907.osm.pbf`（94,746,421,723 バイト） |
| データの時点 | 2026-09-07T00:00:04Z（pbf の頭の `osmosis_replication_timestamp`） |
| 取る所 | https://planet.openstreetmap.org/pbf/planet-260907.osm.pbf （同じ所に `.md5` もある） |
| md5 | `1d5449485830b67089bf7bb2069c842b` |

planet は大きい（約 95 GB）ので、近くのミラー（https://wiki.openstreetmap.org/wiki/Planet.osm#Planet.osm_mirrors ）か BitTorrent を使ってください。

## 版の対応

| 網の版 | 台本（タグ・commit） | planet |
|---|---|---|
| 2026-12-05.2 | `v2026-12-05.2`（commit `9ebaccd`） | planet-260907 |

2026-12-05.2 の manifest には repo と commit の欄がありません。台本との対応は、manifest の `build.scripts_sha256_12`（台本ごとの sha256 の頭 12 字）がタグの中のファイルと一致することで確かめられます。
次の版からは、manifest の `build.repo` と `build.commit` に、作った時の置き場と commit が入ります。

## 要る物

- osmium-tool（確かめた版 1.19.1）
- Python 3.12 と `requirements.txt` の 4 つ（pyosmium・numpy・scipy・shapely）
- 空きディスク：planet のほかに約 4 GB。メモリ：網づくりの最大は約 3.8 GB（確かめた時の値）

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

## 作り方

```
# 1. planet から 4 つの pbf を作る（planet を 2 回読む。数十分〜1 時間ほど）
OSMIUM=osmium ./extract.sh planet-260907.osm.pbf work/

# 2. 網を作る（2 分ほど）
PYTHON=.venv/bin/python ./run_pub.sh 2026-12-05.2 work/ out/
```

出力は `out/<版の名>/manifest.json` と `out/<版の名>/tiles/*.sqlite` です。manifest.json に区画ごとの sha256 があります。

### 1. 切り出し（extract.sh）

| 作る物 | 作り方 |
|---|---|
| `world_poi.osm.pbf` | `osmium tags-filter planet -e world_expr.txt`（観光・歴史・食事・店・公園・自然・滝・国立公園・灯台・ロープウェイの駅など。中身は [world_expr.txt](world_expr.txt)） |
| `admin2.osm.pbf` | `osmium tags-filter planet r/admin_level=2`（国の境） |
| `jp_poi.osm.pbf` | `osmium extract -b 122,20,154,46 -s complete_ways`（東経 122〜154 度・北緯 20〜46 度の囲み。線は欠けずに入れる） |
| `jp_access_bad.osm.pbf` | `osmium tags-filter -R jp_poi.osm.pbf nwr/access=private,customers,no` |

### 2. 網づくり（run_pub.sh が順に流す）

| 段 | 台本 | すること |
|---|---|---|
| 1 | `scripts/world_build.py` | 名前のある所を place 表に入れる。OSM の札から分け（観光・食事・宿・買い物）・種類・屋内外を当てる |
| 2 | `scripts/world_country.py` | 国の境の面から、所に国（ISO 3166-1 の 2 文字）を付ける |
| 3 | `scripts/jp_only.py` | 日本の所だけを残す（国が JP の所と、国の付かない所のうち上の囲みの中の所） |
| 4 | `scripts/world_edges.py` | 所どうしの相性を作る（near・alt・combo。決まりは台本の頭） |
| 5 | `scripts/world_dedup.py` | 同じ所をまとめ、相性を代表につなぎ直す。知られている所の印（notable）を付ける |
| 6 | `scripts/world_access.py` | 一般の人が入れない所を外す・印を付ける（access=private・no と「宿泊客専用」の名前） |
| 7 | `scripts/world_dedup.py` | 外した後にもう一度まとめる |
| 8 | `scripts/world_fame.py` | 知られている度合いの素（name:xx の数・wikipedia の札の数・heritage）を数える |
| 9 | `scripts/world_export_pub.py` | 区画に割って SQLite と manifest.json を書く |

### 区画の割り方

緯度経度の四分木です。世界を経度 45 度・緯度 45 度の 32 枚に割り、1 枚に 60,000 所を超える間は 4 つに割り続けます
（区画の名は `t<経度の番号><緯度の番号>` の後に、割るたびに 0＝北西・1＝北東・2＝南西・3＝南東を足します）。
相性（edges）は a の側の所がある区画のファイルに入ります（b は別の区画のことがあります）。

### 環境変数

| 名前 | 使う台本 | 意味 |
|---|---|---|
| `OSMIUM` | extract.sh・run_pub.sh | osmium の場所（既定 `osmium`） |
| `PYTHON` | run_pub.sh | Python の場所（既定 `python3`） |
| `PLANET_DATE` | world_export_pub.py | planet のデータの日付。run_pub.sh は world_poi.osm.pbf の頭から入れる（osmium extract は頭の日付を残さない） |
| `PLANET_SOURCE` | world_export_pub.py | 元の名（既定 `OpenStreetMap planet`） |
| `BUILD_REPO`・`BUILD_COMMIT` | world_export_pub.py | manifest の build.repo・build.commit（既定はこの置き場の URL と、台本のある git の commit。手を加えたままなら末尾に `-dirty`） |
| `SAME_LINK` | world_dedup.py | 人が確かめて同じ所とした組の JSON（任意。`[{"ids": ["osm:n1", "osm:w2"], "why": "…"}]`）。2026-12-05.2 では使っていない |

`PLANET_DATE` と `PLANET_SOURCE` は、opening_hours のある所の `osm_src` にも書かれます。同じ planet と同じ値なら、区画のファイルの sha256 は毎回同じになります。

## 区画のファイルの中身

- `places`：id（`osm:n…`・`osm:w…`・`osm:r…`）・name・name_local・name_ja・name_en・cat・kind・inout・lat・lon・conf・country・region・ext_s/w/n/e・r_m・osm_hours・osm_src・same_as・notable・wikidata・heritage・fame・name_langs・wp_langs・heritage_lv・access_limited
- `places_rtree`：places の空間の索引
- `edges`：a・b・type（near・alt・combo）・w（0〜1）

列の意味は manifest.json の `fields`・`edge_types`・`name_rule` などにあります。屋内外（inout）と相性は、OSM の種類と位置から決まりで当てた推定です。
