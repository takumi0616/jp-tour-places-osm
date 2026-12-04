#!/bin/bash
# 公開用の網（日本だけ）を、extract.sh で作った pbf から作る。
# 使い方: ./run_pub.sh <版の名> <作業の置き場> <出力の親>
#   読む物: <作業の置き場>/jp_poi.osm.pbf・admin2.osm.pbf・jp_access_bad.osm.pbf・world_poi.osm.pbf（頭の日付だけ）（extract.sh を先に流す）
#   作る物: <作業の置き場>/pub_<版の名>.sqlite（途中の DB）・<出力の親>/<版の名>/manifest.json・tiles/*.sqlite
# 環境変数: PYTHON（既定 python3）・OSMIUM（既定 osmium）
#           PLANET_DATE（既定は world_poi.osm.pbf の頭の osmosis_replication_timestamp の日）・PLANET_SOURCE（既定 "OpenStreetMap planet"）
#           SAME_LINK（任意。人が確かめて同じ所とした組の JSON。world_dedup.py を参照）
set -euo pipefail
VER=${1:?使い方: ./run_pub.sh <版の名> <作業の置き場> <出力の親>}; W=${2:?作業の置き場}; OUT=${3:?出力の親}
PYTHON=${PYTHON:-python3}; OSMIUM=${OSMIUM:-osmium}; S=$(cd "$(dirname "$0")" && pwd)/scripts
JP=$W/jp_poi.osm.pbf; ADM=$W/admin2.osm.pbf; ACC=$W/jp_access_bad.osm.pbf; DB=$W/pub_$VER.sqlite
for f in "$JP" "$ADM" "$ACC"; do [ -s "$f" ] || { echo "無い: $f（extract.sh を先に流す）"; exit 1; }; done
[ ! -e "$OUT/$VER" ] || { echo "もうある: $OUT/$VER"; exit 1; }
if [ -z "${PLANET_DATE:-}" ]; then   # osmium extract は頭の日付を残さないので、tags-filter の出力（world_poi.osm.pbf）から読む
  PLANET_DATE=$("$OSMIUM" fileinfo -g header.option.osmosis_replication_timestamp "$W/world_poi.osm.pbf" | cut -c1-10)
  [ -n "$PLANET_DATE" ] || { echo "planet の日付が読めない。PLANET_DATE=YYYY-MM-DD を入れて流す"; exit 1; }
fi
export PLANET_DATE
echo "planet のデータの日付: $PLANET_DATE"
rm -f "$DB"
"$PYTHON" "$S/world_build.py" "$JP" "$DB"
"$PYTHON" "$S/world_country.py" "$ADM" "$DB"
"$PYTHON" "$S/jp_only.py" "$DB"
"$PYTHON" "$S/world_edges.py" "$DB"
"$PYTHON" "$S/world_dedup.py" "$DB"
"$PYTHON" "$S/world_access.py" "$ACC" "$DB"
"$PYTHON" "$S/world_dedup.py" "$DB"
"$PYTHON" "$S/world_fame.py" "$JP" "$DB"
"$PYTHON" "$S/world_export_pub.py" "$VER" "$DB" "$OUT"
echo "済み: $OUT/$VER"
