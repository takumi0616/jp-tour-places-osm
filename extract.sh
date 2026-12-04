#!/bin/bash
# OSM planet から、網づくりに使う 4 つの pbf を作る（osmium-tool を使う）。
# 使い方: ./extract.sh <planet.osm.pbf> <作業の置き場>
#   作る物（作業の置き場に）:
#     world_poi.osm.pbf     … 観光・食事・宿・買い物などの札の物（world_expr.txt）。世界全体
#     admin2.osm.pbf        … 国の境（relation の admin_level=2）
#     jp_poi.osm.pbf        … world_poi.osm.pbf を北緯 20〜46 度・東経 122〜154 度で切った物（線は欠けずに入れる）
#     jp_access_bad.osm.pbf … jp_poi.osm.pbf のうち access が private・customers・no の物（参照先は入れない）
#   world_poi.osm.pbf・admin2.osm.pbf がもうあれば作り直さない（planet を読むのは時間がかかる）。
# 環境変数: OSMIUM（既定 osmium）
set -euo pipefail
PLANET=${1:?使い方: ./extract.sh <planet.osm.pbf> <作業の置き場>}; W=${2:?使い方: ./extract.sh <planet.osm.pbf> <作業の置き場>}
OSMIUM=${OSMIUM:-osmium}; HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$W"
[ -s "$W/world_poi.osm.pbf" ] || "$OSMIUM" tags-filter "$PLANET" -e "$HERE/world_expr.txt" -o "$W/world_poi.osm.pbf" --overwrite
[ -s "$W/admin2.osm.pbf" ] || "$OSMIUM" tags-filter "$PLANET" r/admin_level=2 -o "$W/admin2.osm.pbf" --overwrite
"$OSMIUM" extract -b 122,20,154,46 -s complete_ways -O -o "$W/jp_poi.osm.pbf" "$W/world_poi.osm.pbf"
"$OSMIUM" tags-filter -R -O -o "$W/jp_access_bad.osm.pbf" "$W/jp_poi.osm.pbf" nwr/access=private,customers,no
echo "済み: $W"
