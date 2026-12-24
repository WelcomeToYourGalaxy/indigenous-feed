#!/usr/bin/env python3
"""
build_divisions.py — writes divisions.json.gz, the table of states, provinces
and regions that harvest_indigenous.py places stories with.

The shared gazetteer (places.json.gz) is a table of towns. It holds few
first-level divisions, so "Ontario" resolved to Ontario, California and
"Paraná" to a city in Argentina. This table is built from Natural Earth's
admin-1 layer (public domain), which carries every division's name in the
languages this wire reads, the country it belongs to and a label point.

Run it only to refresh the table:

    curl -LO https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_admin_1_states_provinces.geojson
    python3 build_divisions.py ne_10m_admin_1_states_provinces.geojson
"""
import gzip
import json
import os
import sys

CORE = ["name", "name_en", "name_local"]
ALL = ["name_es", "name_pt", "name_fr", "name_de", "name_it", "name_nl", "name_sv", "name_id",
       "name_pl", "name_tr", "name_vi", "name_ar", "name_bn", "name_el", "name_fa", "name_hi",
       "name_ja", "name_ko", "name_ru", "name_uk", "name_zh", "name_zht"]
# The languages a country's own press writes its place names in. A division's
# name in one of these can say which country a story is about; its name in any
# other language only places a story once the country is already known, because
# a translation is where the collisions are: the Portuguese for Australia's
# Victoria is Vitória, a city in Brazil.
ES = ["MX", "GT", "HN", "SV", "NI", "CR", "PA", "CO", "VE", "EC", "PE", "BO", "CL", "AR", "PY",
      "UY", "ES", "CU", "DO"]
AR = ["EG", "SA", "AE", "MA", "DZ", "TN", "LY", "IQ", "JO", "SY", "LB", "YE", "OM", "QA", "KW",
      "SD"]
LOCAL = {"BR": ["pt"], "PT": ["pt"], "AO": ["pt"], "MZ": ["pt"], "CA": ["fr"], "FR": ["fr"],
         "BE": ["fr", "nl"], "ID": ["id"], "RU": ["ru"], "UA": ["uk"], "CN": ["zh", "zht"],
         "TW": ["zh", "zht"], "HK": ["zh", "zht"], "JP": ["ja"], "KR": ["ko"],
         "IN": ["hi", "bn"], "BD": ["bn"], "IR": ["fa"], "GR": ["el"], "TR": ["tr"],
         "VN": ["vi"], "DE": ["de"], "AT": ["de"], "CH": ["de", "fr", "it"], "IT": ["it"],
         "NL": ["nl"], "SE": ["sv"], "PL": ["pl"]}
for _c in ES:
    LOCAL[_c] = ["es"]
for _c in AR:
    LOCAL[_c] = ["ar"]


def main(path):
    with open(path, encoding="utf-8") as fh:
        feats = json.load(fh)["features"]
    rows = []
    for f in feats:
        p = f["properties"]
        iso = p.get("iso_a2")
        label = p.get("name_en") or p.get("name")
        lat, lon = p.get("latitude"), p.get("longitude")
        if not iso or len(iso) != 2 or not iso.isalpha() or not label or lat is None or lon is None:
            continue
        iso = iso.upper()
        own, other = [], []
        own_keys = CORE + ["name_" + code for code in LOCAL.get(iso, [])]
        for key in own_keys:
            v = (p.get(key) or "").strip()
            if v and v not in own:
                own.append(v)
        for key in ALL:
            v = (p.get(key) or "").strip()
            if v and v not in own and v not in other:
                other.append(v)
        rows.append([iso, label, round(lat, 3), round(lon, 3), own, other,
                     p.get("abbrev") or "", p.get("postal") or ""])
    rows.sort(key=lambda r: (r[0], r[1]))
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "divisions.json.gz")
    payload = {"source": "Natural Earth 10m admin-1 states and provinces (public domain)",
               "fields": ["iso2", "label", "lat", "lon", "own_names", "other_names",
                          "abbrev", "postal"],
               "rows": rows}
    with gzip.GzipFile(out, "wb", mtime=0) as gz:
        gz.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    print("wrote %s: %d divisions" % (out, len(rows)))


if __name__ == "__main__":
    main(sys.argv[1])
