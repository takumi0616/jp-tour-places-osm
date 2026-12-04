# Scripts to build a network of places in Japan (tournet/2, public variant) from OpenStreetMap

This repository publishes how the network is built (scripts and planet version), in line with ODbL section 4.6.

[日本語](README.md)

These scripts build, from OpenStreetMap (OSM) data only, a set of tourist / food / lodging / shopping places in Japan
and the relations between them (edges), and write them as per-tile SQLite files. No other data source is read.

- Data: **This network is licensed under ODbL 1.0. © OpenStreetMap contributors** ([DATA_LICENSE.md](DATA_LICENSE.md), https://opendatacommons.org/licenses/odbl/1-0/ )
- Scripts: MIT License ([LICENSE](LICENSE))

## Source planet

| Item | Value |
|---|---|
| File | `planet-260907.osm.pbf` (94,746,421,723 bytes) |
| Data timestamp | 2026-09-07T00:00:04Z (`osmosis_replication_timestamp` in the PBF header) |
| Download | https://planet.openstreetmap.org/pbf/planet-260907.osm.pbf (an `.md5` file is next to it) |
| md5 | `1d5449485830b67089bf7bb2069c842b` |

The planet file is large (about 95 GB); please use a nearby mirror (https://wiki.openstreetmap.org/wiki/Planet.osm#Planet.osm_mirrors ) or BitTorrent.

## Version mapping

| Network version | Scripts (tag, commit) | Planet |
|---|---|---|
| 2026-12-05.2 | `v2026-12-05.2` (commit `9ebaccd`) | planet-260907 |

The 2026-12-05.2 manifest has no repo or commit field. Its link to the scripts can be checked by matching `build.scripts_sha256_12` (the first 12 hex digits of the sha256 of each script) in the manifest against the files at the tag.
From the next version on, the manifest records the repository and commit used in `build.repo` and `build.commit`.

## Requirements

- osmium-tool (tested with 1.19.1)
- Python 3.12 and the four packages in `requirements.txt` (pyosmium, numpy, scipy, shapely)
- About 4 GB of free disk in addition to the planet file; building the network peaked at about 3.8 GB of RAM in our test

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

## How to build

```
# 1. Make four PBF files from the planet (reads the planet twice; tens of minutes to an hour)
OSMIUM=osmium ./extract.sh planet-260907.osm.pbf work/

# 2. Build the network (about 2 minutes)
PYTHON=.venv/bin/python ./run_pub.sh 2026-12-05.2 work/ out/
```

The output is `out/<version>/manifest.json` and `out/<version>/tiles/*.sqlite`. manifest.json lists the sha256 of every tile.

### 1. Extraction (extract.sh)

| Output | How |
|---|---|
| `world_poi.osm.pbf` | `osmium tags-filter planet -e world_expr.txt` (tourism, historic, food, shops, parks, natural features, waterfalls, national parks, lighthouses, aerialway stations, etc.; see [world_expr.txt](world_expr.txt)) |
| `admin2.osm.pbf` | `osmium tags-filter planet r/admin_level=2` (country borders) |
| `jp_poi.osm.pbf` | `osmium extract -b 122,20,154,46 -s complete_ways` (lon 122–154 E, lat 20–46 N; ways are kept complete) |
| `jp_access_bad.osm.pbf` | `osmium tags-filter -R jp_poi.osm.pbf nwr/access=private,customers,no` |

### 2. Building (run by run_pub.sh in this order)

| Step | Script | What it does |
|---|---|---|
| 1 | `scripts/world_build.py` | Puts named places into the `place` table; derives category (sightseeing / food / lodging / shopping), kind and indoor/outdoor from OSM tags |
| 2 | `scripts/world_country.py` | Assigns a country (ISO 3166-1 alpha-2) from the country-border polygons |
| 3 | `scripts/jp_only.py` | Keeps only places in Japan (country JP, or no country and inside the box above) |
| 4 | `scripts/world_edges.py` | Builds edges between places (near, alt, combo; rules are in the script header) |
| 5 | `scripts/world_dedup.py` | Merges duplicates, rewires edges to the representative, marks notable places |
| 6 | `scripts/world_access.py` | Removes or marks places the public cannot enter (access=private/no, "guests only" names) |
| 7 | `scripts/world_dedup.py` | Merges again after removal |
| 8 | `scripts/world_fame.py` | Counts fame indicators (number of name:xx tags, wikipedia tags, heritage) |
| 9 | `scripts/world_export_pub.py` | Splits into tiles and writes the SQLite files and manifest.json |

### Tile rule

A latitude/longitude quadtree. The world is first cut into 32 cells of 45° × 45°, and any cell with more than 60,000 places is split into four, repeatedly
(tile names are `t<lon index><lat index>` followed by one digit per split: 0 = NW, 1 = NE, 2 = SW, 3 = SE).
An edge is stored in the tile of its `a` place (its `b` place may be in another tile).

### Environment variables

| Name | Used by | Meaning |
|---|---|---|
| `OSMIUM` | extract.sh, run_pub.sh | Path to osmium (default `osmium`) |
| `PYTHON` | run_pub.sh | Path to Python (default `python3`) |
| `PLANET_DATE` | world_export_pub.py | Data date of the planet; run_pub.sh takes it from the world_poi.osm.pbf header (osmium extract drops it) |
| `PLANET_SOURCE` | world_export_pub.py | Source name (default `OpenStreetMap planet`) |
| `BUILD_REPO`, `BUILD_COMMIT` | world_export_pub.py | build.repo and build.commit in the manifest (default: this repository URL and the git commit of the scripts, with `-dirty` appended if there are uncommitted changes) |
| `SAME_LINK` | world_dedup.py | Optional JSON of manually confirmed duplicate groups (`[{"ids": ["osm:n1", "osm:w2"], "why": "..."}]`); not used for 2026-12-05.2 |

`PLANET_DATE` and `PLANET_SOURCE` are also written into `osm_src` of places that have opening_hours. With the same planet and the same values, the tile files have the same sha256 every time.

## Tile contents

- `places`: id (`osm:n…`, `osm:w…`, `osm:r…`), name, name_local, name_ja, name_en, cat, kind, inout, lat, lon, conf, country, region, ext_s/w/n/e, r_m, osm_hours, osm_src, same_as, notable, wikidata, heritage, fame, name_langs, wp_langs, heritage_lv, access_limited
- `places_rtree`: spatial index of places
- `edges`: a, b, type (near, alt, combo), w (0–1)

Column meanings are in manifest.json (`fields`, `edge_types`, `name_rule`, etc.). Indoor/outdoor (`inout`) and edges are rule-based estimates from OSM kinds and positions.
