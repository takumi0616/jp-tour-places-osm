#!/usr/bin/env python3
"""日本の所だけを残す（world_build.py → world_country.py の後に流す）。
残すのは country＝JP の所と、国の付かなかった所のうち北緯 20〜46 度・東経 122〜154 度の囲みの中の所。ほかの所と、それに付く相性（edge）を消す。
使い方: python3 jp_only.py DB.sqlite
"""
import sqlite3, sys
if len(sys.argv) < 2:
    sys.exit("使い方: python3 jp_only.py DB.sqlite")
c = sqlite3.connect(sys.argv[1])
n0 = c.execute("SELECT count(*) FROM place").fetchone()[0]
c.execute("DELETE FROM place WHERE NOT (country='JP' OR (country IS NULL AND lat BETWEEN 20 AND 46 AND lon BETWEEN 122 AND 154))")
if c.execute("SELECT count(*) FROM sqlite_master WHERE name='edge'").fetchone()[0]:
    c.execute("DELETE FROM edge WHERE a NOT IN (SELECT id FROM place) OR b NOT IN (SELECT id FROM place)")
c.commit()
print(f"所 {n0:,} → 日本 {c.execute('SELECT count(*) FROM place').fetchone()[0]:,}（国 null {c.execute('SELECT count(*) FROM place WHERE country IS NULL').fetchone()[0]:,}）")
