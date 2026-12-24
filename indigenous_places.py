#!/usr/bin/env python3
"""
indigenous_places.py — where a story on the Indigenous peoples wire is.

The first placement layer asked one question, "what is the most specific place
name in this text", and took the answer from a table of towns. A town table
answers confidently and wrongly: "Ontario" is a city in California, "Lok
Sabha" contains a town in Libya, "Lima" is Indonesian for five, "for Sale" is
a city in Morocco, and "Conquista histórica" was an alias of a town in Bahia.
A story with no place in it took the country of the Google News edition that
happened to return it, so Australian stories sat on Washington.

This layer asks two questions in order.

  1  Which country is the story about? Answered from evidence only: a country
     named in the text, a state or province that belongs to one country, a
     people or territory this wire knows, and the words that belong to one
     country's Indigenous law and politics (Adivasi, terra indígena, native
     title, masyarakat adat, First Nation, tribal sovereignty).

  2  Where inside that country? A town, a territory, a state, a sub-national
     area or the country itself, most specific first, and only places that lie
     in the country question 1 settled on.

A place name that the evidence does not back is not used. A story that names
no place is pinned only where the outlet itself belongs to one country (APTN
is Canadian whatever edition carried it) and is then marked approximate, which
the page draws hollow. Otherwise it carries no pin and stays in the list.

Every name is matched with its span. A match lying inside a longer match is
dropped, so "New Mexico" is not Mexico, "Papua New Guinea" is not Indonesia's
Papua, "British Columbia" is not Colombia and "Lok Sabha" is not Sabha.
"""

import gzip
import json
import math
import os
import re
import unicodedata

_HERE = os.path.dirname(os.path.abspath(__file__))
_DIV_PATH = os.path.join(_HERE, "divisions.json.gz")

# --------------------------------------------------------------------------
# Text plumbing
# --------------------------------------------------------------------------
_TOKEN = re.compile(r"[^\W\d_]+", re.UNICODE)
# scripts where a word-boundary test is wrong or unusable: no spaces between
# words (CJK, Thai, Khmer), prefixes written onto the name (Arabic, Hebrew),
# or vowel signs that \w does not count as part of the word (Indic)
_SCAN_SCRIPT = re.compile(
    "[\u0590-\u08ff\u0900-\u0dff\u0e00-\u0fff\u1780-\u17ff"
    "\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")
_INFLECTED = re.compile("[\u0370-\u03ff\u0400-\u04ff]")      # Greek, Cyrillic
_INFLECT_MAX = 3


def fold(text):
    """Lowercase without changing length, and straighten apostrophes."""
    out = []
    for ch in text:
        if ch in "\u2019\u2018\u02bc\u00b4`":
            out.append("'")
            continue
        low = ch.lower()
        out.append(low if len(low) == 1 else ch)
    return "".join(out)


def _plain(text):
    """Accents off, for comparing a matched term with the name it stands for."""
    return "".join(c for c in unicodedata.normalize("NFD", fold(text))
                   if unicodedata.category(c) != "Mn")


def _wordch(ch):
    return unicodedata.category(ch)[0] in "LMN"


def _script_key(ch):
    o = ord(ch)
    if 0x0590 <= o <= 0x08ff:
        return "ar"
    if 0x0900 <= o <= 0x0dff:
        return "in"
    if 0x0e00 <= o <= 0x0fff or 0x1780 <= o <= 0x17ff:
        return "se"
    if 0x3040 <= o <= 0x30ff or 0x3400 <= o <= 0x9fff:
        return "cj"
    if 0xac00 <= o <= 0xd7af:
        return "ko"
    return None


# --------------------------------------------------------------------------
# What this wire knows. Each table is small on purpose and is meant to grow.
# --------------------------------------------------------------------------

# Words that belong to one country's Indigenous law, politics and press, and
# so say which country a story is about without naming it. (iso, weight,
# terms). A term in capitals is matched as written; the rest ignore case.
# Weight 3 is as good as the country's name; 1 is a hint that anything
# stronger overrules.
CUES = [
 ("AU", 3, ["torres strait islander", "torres strait islanders", "aboriginal land rights",
            "aboriginal corporation", "traditional owners", "traditional owner",
            "native title act", "native title tribunal", "indigenous australians",
            "first nations australians", "uluru statement", "closing the gap",
            "aboriginal and torres strait", "stolen generations"]),
 ("AU", 1.5, ["land council", "native title claim", "native title holders", "outback"]),
 ("AU", 1, ["aboriginal"]),
 ("AU", 0.75, ["native title"]),
 ("CA", 3, ["assembly of first nations", "AFN", "indian act", "crown-indigenous",
            "bill c", "treaty 3", "treaty #3", "treaty 6", "treaty no. 6", "treaty 8",
            "treaty no. 8", "treaty 9", "numbered treaties", "inuit nunangat",
            "métis nation", "metis nation", "sixties scoop", "première nation",
            "premières nations", "autochtones du canada"]),
 ("CA", 2, ["first nation", "residential school", "residential schools", "métis"]),
 ("CA", 1, ["aboriginal title", "inuit", "duty to consult"]),
 ("US", 3, ["native american", "native americans", "american indian", "american indians",
            "tribal nations", "tribal nation",
            "bureau of indian affairs", "indian country", "indian health service",
            "interior department", "department of the interior", "BIA",
            "federally recognized", "indian reservation"]),
 ("US", 1.5, ["tribal sovereignty", "tribal consultation", "thanksgiving", "tribal lands",
              "tribal council", "tribal town"]),
 ("US", 1.5, ["BLM"]),
 ("US", 1, ["reservation"]),
 ("IN", 3, ["adivasi", "adivasis", "आदिवासी", "आदिवासियों", "scheduled tribe",
            "scheduled tribes", "scheduled areas", "forest rights act", "gram sabha",
            "gram sabhas", "ग्राम सभा", "ग्रामसभा", "lok sabha", "लोकसभा", "rajya sabha",
            "राज्यसभा", "pesa act", "पेसा", "जल-जंगल-जमीन", "जल, जंगल, जमीन",
            "tribal affairs ministry", "আদিবাসী", "article 371", "naga customary"]),
 ("BR", 3, ["funai", "STF", "MPF", "marco temporal", "apib", "quilombola", "quilombolas",
            "cacique raoni", "raoni metuktire", "raoni"]),
 ("BR", 2, ["terra indígena", "terras indígenas", "terra indigena"]),
 ("BR", 1.5, ["lula"]),
 # Portuguese words, not Brazilian ones: a story in Portuguese about Peru's
 # Amazon uses every one of them
 ("BR", 1, ["demarcação", "demarcações", "amazônia", "povos originários", "garimpo",
            "garimpeiros"]),
 ("MX", 3, ["SCJN", "suprema corte de justicia de la nación", "CDMX", "tren maya",
            "zapatista", "zapatistas", "EZLN", "INPI"]),
 ("ID", 3, ["masyarakat adat", "tanah ulayat", "hak ulayat", "hutan adat", "wilayah adat",
            "tanah adat", "lahan ulayat", "ATR/BPN", "ulayat"]),
 ("PH", 3, ["NCIP", "national commission on indigenous peoples", "ancestral domain",
            "ancestral domains", "lumad", "lumads", "aeta", "ayta", "igorot",
            "cordillera administrative region", "ipra"]),
 ("NZ", 3, ["waitangi tribunal", "treaty of waitangi", "te tiriti"]),
 ("PE", 3, ["aidesep", "mashco piro", "PIACI"]),
 ("EC", 3, ["conaie", "waorani", "yasuní", "yasuni"]),
 ("CO", 3, ["ONIC", "resguardo indígena", "resguardos indígenas", "minga indígena"]),
 ("CL", 2, ["ley indígena", "conadi", "wallmapu"]),
 ("TW", 3, ["原住民族", "原民會", "傳統領域"]),
 ("JP", 3, ["アイヌ"]),
 ("RU", 3, ["коренные малочисленные", "коренных малочисленных"]),
 ("NO", 2, ["fosen"]),
 ("KE", 3, ["ogiek"]),
]

# Territories, homelands and sites this wire's stories keep returning to.
# (iso, label, lat, lon, weight, terms). Weight is how far the name alone
# settles the country; 0 means the name is shared and counts only once the
# country is known from something else.
SPOTS = [
 # --- Australia ---
 ("AU", "Kimberley", -17.3, 125.9, 0, ["kimberley"]),
 ("AU", "Kimberley", -17.3, 125.9, 3, ["kimberley land council"]),
 ("AU", "Pilbara", -21.6, 118.3, 3, ["pilbara", "yindjibarndi", "juukan gorge"]),
 ("AU", "Murujuga", -20.6, 116.8, 3, ["murujuga", "burrup"]),
 ("AU", "Arnhem Land", -12.8, 134.5, 3, ["arnhem land", "yolngu", "yolŋu"]),
 ("AU", "Torres Strait", -10.2, 142.3, 3, ["torres strait", "mabo"]),
 ("AU", "Cape York", -14.0, 142.8, 3, ["cape york"]),
 ("AU", "Riverina", -35.0, 146.0, 3, ["riverina"]),
 ("AU", "Tiwi Islands", -11.6, 130.8, 3, ["tiwi islands", "tiwi"]),
 ("AU", "Alice Springs", -23.7, 133.88, 3, ["alice springs", "mparntwe"]),
 ("AU", "Uluru", -25.34, 131.04, 2, ["uluru", "anangu"]),
 ("AU", "Kakadu", -12.9, 132.5, 3, ["kakadu", "jabiluka"]),
 ("AU", "Quandamooka Country", -27.5, 153.45, 3, ["quandamooka", "minjerribah", "stradbroke"]),
 ("AU", "Budj Bim", -38.08, 141.9, 3, ["budj bim", "gunditjmara"]),
 ("AU", "Victoria", -37.0, 144.75, 2.5, ["victorian", "victoria's treaty", "victorian treaty",
                                           "vic premier", "first peoples' assembly",
                                           "victoria's first nations", "victoria's first peoples",
                                           "treaty victoria", "victoria's aboriginal"]),
 ("AU", "Maralinga", -30.16, 131.6, 3, ["maralinga"]),
 ("AU", "New South Wales", -32.2, 147.0, 3, ["NSW"]),
 ("AU", "Northern Territory", -19.4, 133.4, 3, ["northern land council", "central land council"]),
 ("AU", "Western Australia", -25.3, 122.3, 3, ["noongar"]),
 # --- Canada ---
 ("CA", "British Columbia", 54.7, -124.7, 3, ["B.C.", "BC", "dripa", "بريتش كولومبيا",
                                               "كولومبيا البريطانية", "colombie-britannique"]),
 ("CA", "Wet'suwet'en territory", 54.4, -127.2, 3, ["wet'suwet'en", "coastal gaslink"]),
 ("CA", "Haida Gwaii", 53.25, -132.1, 3, ["haida gwaii", "haida nation"]),
 ("CA", "Cowichan Valley", 48.78, -123.7, 3, ["cowichan"]),
 ("CA", "Vancouver Island", 49.65, -125.45, 3, ["vancouver island"]),
 ("CA", "Ring of Fire, Ontario", 52.8, -86.1, 0, ["ring of fire"]),
 ("CA", "James Bay", 53.0, -79.5, 3, ["james bay", "eeyou istchee", "eeyou"]),
 ("CA", "Nunavik", 58.5, -72.0, 3, ["nunavik"]),
 ("CA", "Grassy Narrows", 50.17, -94.02, 3, ["grassy narrows"]),
 ("CA", "Kamloops", 50.67, -120.33, 3, ["tk'emlúps", "kamloops indian residential"]),
 ("CA", "Six Nations of the Grand River", 43.05, -80.1, 3, ["six nations of the grand river"]),
 # --- United States ---
 ("US", "Navajo Nation", 36.1, -109.6, 3, ["navajo nation", "navajo", "diné"]),
 ("US", "Hopi Reservation", 35.8, -110.5, 3, ["hopi"]),
 ("US", "Standing Rock", 45.75, -101.2, 3, ["standing rock", "dakota access"]),
 ("US", "Pine Ridge", 43.3, -102.55, 3, ["pine ridge", "oglala"]),
 ("US", "Black Hills", 44.0, -103.75, 3, ["black hills"]),
 ("US", "Bears Ears", 37.63, -109.86, 3, ["bears ears"]),
 ("US", "Oak Flat", 33.31, -111.05, 3, ["oak flat", "chi'chil biłdagoteel"]),
 ("US", "Mauna Kea", 19.82, -155.47, 3, ["mauna kea", "maunakea"]),
 ("US", "Cheyenne River", 45.0, -101.2, 3, ["cheyenne river"]),
 ("US", "Tohono O'odham Nation", 32.1, -111.9, 3, ["tohono o'odham"]),
 ("US", "Mescalero Apache Reservation", 33.16, -105.77, 3, ["mescalero"]),
 ("US", "Fort McDowell Yavapai Nation", 33.63, -111.68, 3, ["fort mcdowell"]),
 ("US", "Klamath Basin", 42.2, -121.8, 3, ["klamath"]),
 ("US", "Yakama Nation", 46.3, -120.7, 3, ["yakama"]),
 ("US", "Lummi Nation", 48.78, -122.65, 3, ["lummi"]),
 ("US", "Fort Hall Reservation", 43.03, -112.43, 3, ["shoshone-bannock", "fort hall"]),
 ("US", "Isabella Reservation, Michigan", 43.6, -84.77, 3, ["saginaw chippewa", "saginaw tribe"]),
 ("US", "Thacker Pass", 41.7, -118.05, 3, ["thacker pass"]),
 ("US", "Cherokee Nation", 35.91, -94.97, 3, ["cherokee nation"]),
 ("US", "Washington state", 47.4, -120.5, 3, ["washington state", "washington tribes",
                                              "washington tribe", "washington's tribes",
                                              "western washington", "eastern washington"]),
 ("US", "Alaska", 64.2, -149.5, 3, ["alaska native", "alaska natives"]),
 ("US", "Ontario, California", 34.06, -117.65, 4, ["ontario, california", "ontario, calif."]),
 ("US", "Washington DC", 38.9, -77.04, 3, ["washington, d.c.", "washington dc", "washington d.c."]),
 # --- Mexico ---
 ("MX", "Mexico City", 19.43, -99.13, 3, ["CDMX", "ciudad de méxico", "mexico city"]),
 # --- Brazil ---
 ("BR", "Xingu", -11.2, -53.2, 3, ["xingu"]),
 ("BR", "Santa Cruz do Xingu", -10.15, -52.39, 3, ["santa cruz do xingu"]),
 ("BR", "Yanomami territory", 2.5, -63.5, 2, ["yanomami"]),
 ("BR", "Tapajós", -6.5, -57.5, 3, ["munduruku", "tapajós", "tapajos"]),
 ("BR", "Kapôt Nhĩnore", -9.9, -52.4, 3, ["kapôt nhĩnore", "kapôt nhinore", "kapôt nhnore",
                                           "kapot nhinore"]),
 ("BR", "Vale do Javari", -5.2, -71.5, 3, ["vale do javari", "javari valley"]),
 ("BR", "Raposa Serra do Sol", 4.3, -60.3, 3, ["raposa serra do sol"]),
 ("BR", "Arariboia", -5.3, -46.3, 3, ["arariboia", "araribóia"]),
 ("BR", "Mato Grosso do Sul", -22.5, -55.0, 3, ["guarani-kaiowá", "guarani kaiowá",
                                                 "guarani-kaiowa"]),
 ("BR", "Southern Bahia", -16.8, -39.3, 3, ["pataxó", "pataxo"]),
 # --- Andes and Amazon ---
 ("PE", "Madre de Dios", -11.5, -71.0, 3, ["mashco piro"]),
 ("EC", "Yasuní", -1.0, -76.0, 3, ["yasuní", "yasuni"]),
 ("EC", "Sarayaku", -1.73, -77.48, 3, ["sarayaku"]),
 ("CL", "La Araucanía", -38.7, -72.3, 3, ["araucanía", "araucania", "wallmapu"]),
 ("AR", "Río Negro", -40.0, -67.0, 1.25, ["río negro", "rio negro"]),
 ("PE", "Peruvian Amazon", -6.0, -75.0, 4, ["amazonía peruana", "amazonia peruana",
                                             "amazônia peruana", "peruvian amazon",
                                             "amazonie péruvienne"]),
 ("BR", "Brazilian Amazon", -4.5, -60.0, 4, ["amazonía brasileña", "amazonia brasileña",
                                              "amazônia brasileira", "brazilian amazon",
                                              "amazônia legal", "amazonie brésilienne"]),
 ("EC", "Ecuadorian Amazon", -1.5, -76.5, 4, ["amazonía ecuatoriana", "amazonia ecuatoriana",
                                               "amazônia equatoriana", "ecuadorian amazon"]),
 ("CO", "Colombian Amazon", -1.0, -72.0, 4, ["amazonía colombiana", "amazonia colombiana",
                                              "amazônia colombiana", "colombian amazon"]),
 ("BO", "Bolivian Amazon", -14.5, -65.0, 4, ["amazonía boliviana", "amazonia boliviana",
                                              "amazônia boliviana", "bolivian amazon"]),
 ("VE", "Venezuelan Amazon", 5.0, -65.0, 4, ["amazonía venezolana", "amazonia venezolana",
                                              "amazônia venezuelana", "venezuelan amazon"]),
 ("CO", "La Guajira", 11.8, -72.4, 2, ["wayuu", "wayúu"]),
 ("BO", "TIPNIS", -16.0, -65.8, 3, ["tipnis"]),
 # --- India ---
 ("IN", "Hasdeo Arand", 22.83, 82.6, 3, ["hasdeo", "हसदेव"]),
 ("IN", "Niyamgiri", 19.67, 83.4, 3, ["niyamgiri"]),
 ("IN", "Bastar", 19.1, 81.95, 3, ["bastar", "बस्तर"]),
 ("IN", "Bhopal", 23.26, 77.41, 3, ["bhopal", "भोपाल"]),
 ("IN", "Dindori", 22.94, 81.08, 3, ["dindori", "डिंडोरी"]),
 ("IN", "Betul", 21.9, 77.9, 3, ["बैतूल"]),
 ("IN", "Sundargarh", 22.12, 84.03, 3, ["sundargarh", "सुंदरगढ़"]),
 ("IN", "Siang valley", 28.1, 95.0, 3, ["siang", "सियांग"]),
 ("IN", "Great Nicobar", 7.0, 93.8, 3, ["great nicobar", "nicobar"]),
 ("IN", "Jharkhand", 23.5, 85.1, 3, ["झारखंड"]),
 ("IN", "Chhattisgarh", 21.8, 82.3, 3, ["छत्तीसगढ़", "छत्तीसगढ"]),
 ("IN", "Odisha", 20.6, 84.4, 3, ["orissa", "उड़ीसा"]),
 ("IN", "Madhya Pradesh", 22.9, 78.4, 3, ["मध्यप्रदेश"]),
 ("IN", "Arunachal Pradesh", 28.0, 94.5, 3, ["arunachal"]),
 # --- Southeast Asia ---
 ("ID", "Leuser Ecosystem", 3.8, 97.5, 3, ["leuser"]),
 ("ID", "Mentawai", -1.6, 99.2, 3, ["mentawai"]),
 ("ID", "Tana Toraja", -3.0, 119.9, 3, ["toraja"]),
 ("ID", "Simalungun", 2.95, 99.05, 3, ["simalungun"]),
 ("ID", "North Sumatra", 2.2, 99.0, 3, ["sumut", "north sumatra"]),
 ("ID", "West Kalimantan", 0.0, 111.5, 3, ["kalbar", "west kalimantan"]),
 ("ID", "Papua", -4.0, 138.0, 0, ["papua", "tanah papua", "west papua"]),
 ("ID", "Kalimantan", -0.5, 114.0, 3, ["kalimantan"]),
 ("ID", "Sumatra", 0.0, 101.5, 3, ["sumatra", "sumatera"]),
 ("ID", "Sulawesi", -2.0, 120.5, 3, ["sulawesi"]),
 ("PH", "Cordillera", 17.3, 121.0, 3, ["cordillera administrative region", "NCIP-CAR",
                                         "cordillera region"]),
 ("PH", "Cordillera", 17.3, 121.0, 0, ["cordillera"]),
 ("PH", "Mindanao", 7.8, 125.0, 3, ["mindanao"]),
 ("PH", "Bataan", 14.68, 120.45, 3, ["bataan"]),
 ("PH", "Kasibu, Nueva Vizcaya", 16.32, 121.29, 3, ["kasibu"]),
 ("MY", "Sarawak", 2.5, 113.0, 3, ["sarawak", "penan"]),
 ("MY", "Sabah", 5.5, 117.0, 3, ["sabah"]),
 # --- elsewhere ---
 ("KE", "Mau Forest", -0.5, 35.6, 3, ["mau forest", "ogiek"]),
 ("TZ", "Ngorongoro", -3.2, 35.5, 3, ["ngorongoro"]),
 ("BD", "Chittagong Hill Tracts", 22.6, 92.2, 3, ["chittagong hill tracts"]),
 ("NO", "Fosen", 63.9, 10.3, 3, ["fosen"]),
 ("NZ", "Waitangi", -35.27, 174.08, 0, ["waitangi"]),
]

# Country names and demonyms the shared gazetteer does not carry, in the
# languages this wire reads. (iso, weight, terms); a demonym is worth less than
# the name, because "British nuclear testing" is not a story about Britain.
COUNTRY_ALIASES = [
 ("US", 3, ["united states", "estados unidos", "ee.uu.", "EUA", "états-unis", "US",
            "amerika serikat"]),
 ("GB", 3, ["UK", "u.k.", "reino unido", "royaume-uni"]),
 ("NZ", 3, ["nueva zelanda", "nova zelândia", "selandia baru", "aotearoa", "nouvelle-zélande"]),
 ("EC", 3, ["équateur", "equador", "ekuador"]), ("EC", 2, ["ecuatoriana", "ecuatoriano", "equatoriana"]),
 ("CO", 3, ["colômbia", "kolombia"]), ("CO", 2, ["colombiana", "colombiano"]),
 ("BO", 3, ["bolívia"]), ("BO", 2, ["boliviana", "boliviano"]),
 ("PE", 2, ["peruana", "peruano", "peruanas", "peruanos", "péruvienne"]),
 ("BR", 2, ["brasileña", "brasileño", "brasileira", "brasileiras", "brasileiros", "brésilienne"]),
 ("VE", 2, ["venezolana", "venezolano", "venezuelana"]),
 ("CL", 2, ["chilena", "chileno"]), ("MX", 2, ["mexicana", "mexicano", "mexicanas"]),
 ("AR", 2, ["argentino", "argentinos"]),
 ("CA", 2, ["canadiense", "canadienne", "canadense"]),
 ("AU", 3, ["austrália"]), ("AU", 2, ["australiana", "australiano"]),
 ("GT", 2, ["guatemalteca", "guatemalteco"]), ("HN", 2, ["hondureña", "hondureño"]),
 ("NI", 3, ["nicarágua"]), ("NI", 2, ["nicaragüense"]),
 ("PA", 2, ["panameña", "panameño"]), ("PY", 3, ["paraguai"]), ("PY", 2, ["paraguaya", "paraguayo"]),
 ("ID", 3, ["indonésia"]), ("KE", 3, ["quênia", "kenia"]), ("NO", 3, ["noruega"]),
 ("SE", 3, ["suécia", "suecia"]), ("RU", 3, ["rússia", "rusia"]), ("JP", 3, ["japão"]),
 ("GF", 3, ["guiana francesa", "guayana francesa"]), ("PG", 3, ["papua nugini"]),
 ("ZA", 3, ["south africa", "sudáfrica", "áfrica do sul"]), ("ZA", 2, ["south african"]),
 ("SR", 2, ["surinamese"]), ("GY", 2, ["guyanese"]), ("NP", 2, ["nepalese"]),
]
_DEMONYM = re.compile(r"(?:ian|ean|ese|ish|ine|ans?|is|ois|ais|aise|enne)$")

# Regions that are not one country. A story naming only these is pinned on the
# region; (region, subregion, label, lat, lon, terms).
AREAS = [
 ("americas-s", "la-amz", "Amazon Basin", -4.0, -62.0,
  ["amazon", "amazonia", "amazonía", "amazônia", "amazonie", "amazonas basin", "amazonian"]),
 ("americas-s", None, "Latin America", -12.0, -60.0,
  ["latin america", "américa latina", "latinoamérica", "america latina"]),
 ("europe", "eu-n", "Sápmi", 68.0, 21.0, ["sápmi", "sapmi"]),
 ("polar", "pol-arc", "Arctic", 78.0, 0.0, ["arctic", "ártico", "arctique"]),
 ("asia-se", "se-mar", "Borneo", 0.9, 114.0, ["borneo"]),
 ("africa", "africa-c", "Congo Basin", 0.0, 20.0, ["congo basin", "bassin du congo"]),
]
# A body that sits in one place and speaks about everywhere. Used only for a
# story that names no country: (label, lat, lon, lowercase terms).
BODIES = [
 ("Geneva (UN Expert Mechanism)", 46.22, 6.14,
  ["expert mechanism on the rights of indigenous peoples", "emrip"]),
 ("New York (UN Permanent Forum)", 40.75, -73.97,
  ["permanent forum on indigenous issues", "unpfii"]),
 ("San José (Inter-American Court)", 9.93, -84.08,
  ["inter-american court", "corte interamericana", "corte idh"]),
]
# the Amazon inside one country is that country's Amazon, not the basin's centre
AMAZON_PLACE = {"BR": "br-amz", "PE": "pe-amz", "CO": "co-amz", "EC": "ec-amz",
                "BO": "bo-amz", "VE": "ve-amz"}

# Names that look like places and are not: outlets, bodies, and the word
# "Indian", which in this wire is a legal term in three countries far more
# often than it means India. A match inside any of these is discarded.
MASKS = [
 "washington post", "new york times", "south china morning post", "al jazeera",
 "amazon watch", "survival international", "cultural survival", "global witness",
 "the guardian", "guardian australia", "indian", "indians", "kanak-kanak",
 "human rights watch", "amnesty international", "new guinea singing", "san francisco chronicle",
 "indian country today", "the conversation", "turkey dinner", "turkey farmers",
 "turkey farm", "turkey hunt", "turkey hunting", "wild turkey", "turkey vulture",
 "turkey season", "turkey feathers", "thanksgiving turkey", "inter-american",
 "interamericana", "corte idh", "cidh", "latin american", "south american",
 "north american", "central american", "pan-american", "panamerican",
]

# An outlet that belongs to one country places an otherwise unplaced story
# there, approximately. Matched against the outlet name, lowercase.
OUTLET_HOME = [
 ("aptn", "CA"), ("alberta native news", "CA"), ("windspeaker", "CA"), ("nunatsiaq", "CA"),
 ("cbc", "CA"), ("the globe and mail", "CA"), ("todayville", "CA"), ("ctv", "CA"),
 ("turtle island news", "CA"), ("global news", "CA"), ("the narwhal", "CA"), ("the tyee", "CA"),
 ("national observer", "CA"),
 ("national indigenous times", "AU"), ("nit.com.au", "AU"), ("nitv", "AU"),
 ("australian broadcasting", "AU"), ("department of the prime minister and cabinet", "AU"),
 ("ict news", "US"), ("indian country today", "US"), ("native news online", "US"),
 ("te ao", "NZ"), ("rnz", "NZ"),
 ("mongabay — brasil", "BR"), ("gov.br", "BR"), ("conselho indigenista", "BR"),
 ("instituto socioambiental", "BR"),
 ("mongabay — india", "IN"), ("down to earth", "IN"), ("the indian tribal", "IN"),
 ("mooknayak", "IN"), ("people's archive of rural india", "IN"),
]
# A Google News edition says little about where a story happened: the English,
# Spanish, Portuguese, French, Arabic, Russian, German and Chinese editions
# all carry one another's stories. Only where a language is read in one
# country is the edition's country worth an approximate pin.
EDITION_LANGS = {"hi": "IN", "id": "ID", "ja": "JP", "ko": "KR", "vi": "VN", "th": "TH",
                 "tr": "TR", "fa": "IR", "el": "GR", "pl": "PL", "uk": "UA", "sv": "SE",
                 "it": "IT"}

# Countries that are also a first name. "Jordan Peterson" and "Chad Smith" are
# people: the name is dropped when a capitalised word follows it in a headline
# that is not capitalised throughout.
FIRST_NAMES = {"jordan", "chad", "georgia"}

# Curated terms that are also an everyday word or a first name. These count
# only where the text capitalises them.
CAP_GUARD = {"turkey", "chad", "jordan", "mali", "china", "chile", "panama", "maya", "dene",
             "cree", "kanak", "apache", "hopi", "dakota", "korea", "tonga", "guam",
             "georgia", "niger", "guinea", "samoa", "palau", "oman", "iran"}
# peoples and words that live on both sides of a border: a hint, not a verdict
SHARED = {"ojibwe", "anishinaabe", "maya", "maasai", "aymara", "quechua", "sápmi",
          "tuareg", "batwa", "papua", "bedouin", "kurdish", "dayak", "berber", "amazigh",
          "patagonia", "hmong laos", "sámi parliament", "samer", "wayana", "garífuna",
          "miskito", "inupiat", "yupik", "gwich'in", "tibetan"}

# Division names that are a surname, a company, a compass point or a word.
# They place a story once the country is known and never decide the country.
DIV_WEAK = {"patagonia", "kashmir", "crimea", "libertador", "o'higgins", "esmeraldas",
            "orellana", "kivu", "kurdistan", "macquarie", "lapland", "federal", "distrito federal", "federal district", "capital district",
            "national capital", "metropolitan", "metropolitana", "washington", "georgia", "victoria", "guerrero", "hidalgo", "morelos", "colima",
            "meta", "sucre", "bolívar", "córdoba", "cesar", "santander", "san martín",
            "la libertad", "la paz", "santa cruz", "san juan", "nelson", "canterbury",
            "wellington", "marlborough", "west coast", "northland", "southland", "tasman",
            "western", "eastern", "northern", "southern", "central", "north", "south",
            "east", "west", "gulf", "coast", "centre", "centro", "norte", "sur", "nord",
            "sud", "est", "ouest", "oeste", "leste", "capital", "amazonas", "punjab",
            "florida", "granada", "colón", "union", "la unión", "valle", "caldas", "lima",
            "pará", "acre", "goa", "bali", "ica", "pasco", "junín", "salta", "formosa",
            "chaco", "misiones", "corrientes", "mendoza", "madrid", "luxembourg", "limón",
            "los ríos", "los lagos", "atlántico", "magdalena", "tolima", "huila", "arauca",
            "boyacá", "nariño", "ontario county", "champagne", "grand est", "maine",
            "new york", "virginia", "indiana", "jersey", "kent", "reading", "bath", "derby",
            "bury", "poole", "york", "moray", "angus", "mayo", "cork", "kerry", "clare",
            "down", "antrim", "tyrone", "nord-est", "sud-est", "south east", "north east",
            "north west", "south west", "midlands", "highlands", "western province",
            "eastern province", "northern province", "southern province", "central province",
            "apure", "sinaloa", "tabasco", "chihuahua", "puebla", "durango", "aguascalientes"}
# federations whose first-level names are household words in this wire: one of
# their states or provinces is evidence for the country without further proof
DIV_FEDERAL = {"US", "CA", "AU", "BR", "IN", "MX"}
# countries whose divisions may settle the country when the name is long,
# belongs to no other country and is not a town elsewhere
DIV_EVIDENCE = DIV_FEDERAL | {"ID", "MY", "PE", "CO", "CL", "AR", "BO", "EC", "VE", "RU",
                              "CN", "JP", "NO", "SE", "FI"}
# AP-style state abbreviations that are also a word are left out
US_ABBREV_SKIP = {"Ind.", "Miss.", "Mass.", "Ill.", "Me.", "La.", "Pa.", "Va.", "Md.", "Ga.",
                  "Ky.", "Mo.", "Del.", "Kan.", "Ala.", "Ark.", "Ore.", "Idaho", "Ohio",
                  "Iowa", "Utah", "Texas", "Maine", "Alaska", "Hawaii", "Vt.", "Ct.", "Wis."}
# Brazilian headlines name a state by its two letters: "em MT", "no MS", "(PA)"
_BR_UF = ("AC|AL|AM|AP|BA|CE|DF|ES|GO|MA|MG|MS|MT|PA|PB|PE|PI|PR|RJ|RN|RO|RR|RS|SC|SE|SP|TO")
_BR_UF_RE = re.compile(
    r"(?:(?<![\w])(?:em|no|na|de|do|da)\s+|[(/,\-–]\s?)(" + _BR_UF + r")(?![\w])")

# Town names that are an everyday word in a language this wire reads.
TOWN_STOP = {"sale", "salé", "lima", "serra", "conquista", "warisan", "sabha", "mobile",
             "reading", "bath", "nice", "march", "split", "orange", "union", "liberty",
             "hope", "eden", "paradise", "mission", "reserve", "victoria", "santa cruz",
             "san juan", "la paz", "trinidad", "concepción", "esperanza", "progreso",
             "libertad", "independence", "justice", "media", "police", "chief", "council",
             "surprise", "enterprise", "normal", "university", "college", "central",
             "kajang", "batu", "bima", "tebo", "salto", "planalto", "colinas", "barreiras",
             "estrela", "vitória", "natal", "belém", "campo", "prado", "moreno", "luz",
             "washington", "georgia", "ontario", "paraná", "amazonas", "maranhão", "quebec",
             "québec", "oklahoma", "mexico", "méxico", "guatemala", "panama", "panamá",
             "new york", "kansas", "buffalo", "phoenix", "billings", "bend", "eureka",
             "tribal", "treaty", "nation", "federal", "page", "price", "gap", "hay",
             "bandung", "jambi", "riau", "papua", "kimberley", "darwin", "broome"}

LOCATIVE = [
 " in ", " at ", " near ", " into ", " inside ", " across ", " throughout ", " from ",
 " of ", " outside ", " around ", " im ", " en ", " au ", " aux ", " à ", " al ", " nel ",
 " nella ", " em ", " no ", " na ", " nos ", " nas ", " do ", " da ", " de ", " del ",
 " di ", " ke ", " dari ", " sur ", " dans ", " van ", " naar ", " uit ", " w ", " v ",
 " в ", " на ", " у ", " до ",
]
_LOC_MAX = 9

# country points for the countries this wire splits into several places, and
# a few the gazetteer pins on a city that is not what "the country" means
COUNTRY_POINT = {
 "US": ("United States", 39.0, -98.0), "CA": ("Canada", 58.0, -100.0),
 "MX": ("Mexico", 23.0, -102.0), "BR": ("Brazil", -10.8, -52.9),
 "IN": ("India", 22.0, 79.0), "AU": ("Australia", -25.0, 134.0),
 "CO": ("Colombia", 4.0, -73.0), "EC": ("Ecuador", -1.4, -78.4),
 "VE": ("Venezuela", 7.0, -66.0), "RU": ("Russia", 61.0, 99.0),
 "CN": ("China", 35.9, 104.2), "PG": ("Papua New Guinea", -6.3, 143.9),
 "ID": ("Indonesia", -2.5, 118.0), "PE": ("Peru", -9.2, -75.0),
 "BO": ("Bolivia", -16.3, -63.6), "GB": ("United Kingdom", 54.0, -2.5),
}

# Where a state or a named territory files in the taxonomy when the nearest
# place by distance would be the wrong one. Brazil's Legal Amazon reaches far
# south of the point that stands for it.
HOME_PLACE = {
 ("BR", "Acre"): "br-amz", ("BR", "Amazonas"): "br-amz", ("BR", "Amapá"): "br-amz",
 ("BR", "Pará"): "br-amz", ("BR", "Rondônia"): "br-amz", ("BR", "Roraima"): "br-amz",
 ("BR", "Mato Grosso"): "br-amz", ("BR", "Tocantins"): "br-amz", ("BR", "Maranhão"): "br-amz",
 ("BR", "Bahia"): "br-ne", ("BR", "Ceará"): "br-ne", ("BR", "Pernambuco"): "br-ne",
 ("BR", "Piauí"): "br-ne", ("BR", "Rio Grande do Norte"): "br-ne", ("BR", "Paraíba"): "br-ne",
 ("BR", "Alagoas"): "br-ne", ("BR", "Sergipe"): "br-ne", ("BR", "Goiás"): "br-ne",
 ("BR", "Distrito Federal"): "br-ne", ("BR", "Federal District"): "br-ne",
 ("BR", "Rio Grande do Sul"): "br-s", ("BR", "Santa Catarina"): "br-s", ("BR", "Paraná"): "br-s",
 ("BR", "São Paulo"): "br-s", ("BR", "Rio de Janeiro"): "br-s", ("BR", "Espírito Santo"): "br-s",
 ("BR", "Minas Gerais"): "br-s", ("BR", "Mato Grosso do Sul"): "br-s",
 ("BR", "Xingu"): "br-amz", ("BR", "Santa Cruz do Xingu"): "br-amz",
 ("BR", "Kapôt Nhĩnore"): "br-amz", ("BR", "Arariboia"): "br-amz", ("BR", "Tapajós"): "br-amz",
 ("BR", "Yanomami territory"): "br-amz", ("BR", "Vale do Javari"): "br-amz",
 ("BR", "Raposa Serra do Sol"): "br-amz", ("BR", "Southern Bahia"): "br-ne",
 ("PE", "Madre de Dios"): "pe-amz", ("PE", "Loreto"): "pe-amz", ("PE", "Ucayali"): "pe-amz",
 ("PE", "Amazonas"): "pe-amz", ("PE", "San Martín"): "pe-amz",
 ("CO", "Amazonas"): "co-amz", ("CO", "Putumayo"): "co-amz", ("CO", "Caquetá"): "co-amz",
 ("CO", "Guaviare"): "co-amz", ("CO", "Vaupés"): "co-amz", ("CO", "Guainía"): "co-amz",
 ("EC", "Yasuní"): "ec-amz", ("EC", "Sarayaku"): "ec-amz", ("EC", "Sucumbíos"): "ec-amz",
 ("EC", "Orellana"): "ec-amz", ("EC", "Pastaza"): "ec-amz", ("EC", "Napo"): "ec-amz",
 ("EC", "Morona Santiago"): "ec-amz", ("EC", "Zamora Chinchipe"): "ec-amz",
 ("VE", "Amazonas"): "ve-amz", ("VE", "Bolívar"): "ve-amz",
 ("BO", "TIPNIS"): "bo-amz", ("BO", "El Beni"): "bo-amz", ("BO", "Pando"): "bo-amz",
}

# place ids whose leading token is not the ISO code of the country they are in
PID_ISO = {"uk": ["GB"], "pg-ind": ["PG"], "il": ["IL"], "eu": [], "arctic": [],
           "do": ["DO", "HT", "JM", "PR", "DM"], "sa": ["SA", "AE", "OM", "QA", "KW"],
           "ws": ["WS", "TO", "TV", "KI", "MH", "PW", "GU", "PF"], "ru-sib": ["RU"],
           "ru-eu": ["RU"], "ru": ["RU"], "gl": ["GL"], "kr": ["KR"], "cd": ["CD"],
           "cg": ["CG"], "nc": ["NC"]}


def _pid_isos(pid):
    if pid in PID_ISO:
        return PID_ISO[pid]
    head = pid.split("-")[0]
    return [head.upper()] if len(head) == 2 else []


class Match(object):
    __slots__ = ("start", "end", "kind", "iso", "label", "lat", "lon", "pid", "w",
                 "title", "scene", "caps", "area", "ok")

    def __init__(self, start, end, kind, iso=None, label=None, lat=None, lon=None,
                 pid=None, w=0.0, area=None):
        self.start, self.end, self.kind = start, end, kind
        self.iso, self.label, self.lat, self.lon = iso, label, lat, lon
        self.pid, self.w, self.area = pid, w, area
        self.title = self.scene = self.caps = False
        self.ok = True


# how specific each kind of match is
_SPEC = {"town": 5, "spot": 4, "division": 3, "place": 2, "country": 1, "cue": 0}


class Placer(object):
    def __init__(self, geo3, coords, gazetteer=None):
        self.coords = coords
        self.gaz = gazetteer
        self.by_first = {}      # first word -> [(term, case_sensitive, payload)]
        self.scan = {}          # script key -> [(term, payload)]
        self.iso_region = {}    # ISO -> (region, sub or None)
        self.places_of = {}     # ISO -> [pid]
        self.pid_home = {}      # pid -> (region, sub)
        self.country_names = set()
        self.locale = {}
        self.div_by_postal = {}
        self._labels = {}
        self._gaz_div = []

        self._load_geo(geo3)
        self._load_gazetteer()
        self._load_divisions()
        self._load_own()
        for bucket in self.by_first.values():
            bucket.sort(key=lambda row: -len(row[0]))
        for bucket in self.scan.values():
            bucket.sort(key=lambda row: -len(row[0]))

    # ------------------------------------------------------------ loading
    def _add(self, term, payload, case=False):
        term = term.strip()
        if not term:
            return
        key = fold(term)
        if _SCAN_SCRIPT.search(key):
            sk = next((_script_key(c) for c in key if _script_key(c)), "ar")
            self.scan.setdefault(sk, []).append((key, payload))
            return
        head = _TOKEN.search(key)
        if not head:
            return
        self.by_first.setdefault(head.group(0), []).append((key, term if case else None, payload))

    def _load_geo(self, geo3):
        subs_of = {}
        for rid, _rl, sublist in geo3:
            for sid, _sl, plist in sublist:
                for pid, plabel, terms in plist:
                    self.pid_home[pid] = (rid, sid)
                    self._labels[pid] = plabel
                    isos = _pid_isos(pid)
                    for iso in isos:
                        self.places_of.setdefault(iso, []).append(pid)
                        subs_of.setdefault(iso, [])
                        if (rid, sid) not in subs_of[iso]:
                            subs_of[iso].append((rid, sid))
                    whole = len(pid) == 2 and len(isos) == 1
                    pt = self.coords.get(pid)
                    for term in terms:
                        low = term.lower()
                        w = (0.75 if low in SHARED else 1.0 if low == "mapuche"
                             else 3.0 if whole and term == terms[0] else 2.5)
                        self._add(term, {
                            "kind": "country" if whole else "place",
                            "iso": isos[0] if len(isos) == 1 else None,
                            "label": plabel, "lat": pt[0] if pt else None,
                            "lon": pt[1] if pt else None, "pid": pid, "w": w,
                            "caps": low in CAP_GUARD})
        if "IL" in subs_of:
            subs_of.setdefault("PS", subs_of["IL"])
            self.places_of.setdefault("PS", self.places_of.get("IL", []))
        for iso, homes in subs_of.items():
            # a country lying in one subregion files there; one split across
            # two (Brazil, Peru) files under the region and no further
            self.iso_region[iso] = (homes[0][0], homes[0][1] if len(homes) == 1 else None)

    def _load_gazetteer(self):
        g = self.gaz
        if g is None:
            return
        self.locale = getattr(g, "LOCALE", {}) or {}
        names = {}
        for iso, pt in self.locale.items():
            names[_plain(pt[0])] = iso
        for term, e in g.TABLE.items():
            label, lat, lon, rank, guard = e[0], e[1], e[2], e[3], e[4]
            cc = e[5] if len(e) > 5 else None
            if rank == 1:
                self.country_names.add(fold(term))
                demonym = (fold(term) != fold(label) and not _SCAN_SCRIPT.search(term)
                           and bool(_DEMONYM.search(term)) and len(term) > 4)
                self._add(term, {"kind": "country", "iso": cc, "label": label, "lat": lat,
                                 "lon": lon, "w": 2.0 if demonym else 3.0,
                                 "caps": bool(guard)})
            elif rank == 2:
                if cc:
                    # held back until the division table is in: where both
                    # know a state, the table's label point is the state's
                    # middle and the gazetteer's is its largest city
                    self._gaz_div.append((term, {
                        "kind": "division", "iso": cc, "label": label, "lat": lat, "lon": lon,
                        "w": 0.0 if fold(term) in DIV_WEAK else 2.0, "caps": bool(guard)}))
                else:
                    self._add(term, {"kind": "area", "label": label, "lat": lat, "lon": lon,
                                     "area": (None, None)})
            else:
                city, _, country = label.partition(",")
                latin = not _SCAN_SCRIPT.search(term) and not _INFLECTED.search(term)
                if latin and _plain(term) != _plain(city):
                    # an alias. If it is the country's own name the entry is
                    # the country; any other alias is a transliteration nobody
                    # checked, and those are where the false towns came from.
                    if cc and (_plain(term) == _plain(country.strip()) or
                               names.get(_plain(term)) == cc):
                        self.country_names.add(fold(term))
                        self._add(term, {"kind": "country", "iso": cc,
                                         "label": country.strip() or label, "lat": lat,
                                         "lon": lon, "w": 3.0, "caps": bool(guard)})
                    continue
                self._add(term, {"kind": "town", "iso": cc, "label": label, "lat": lat,
                                 "lon": lon, "w": 0.0, "caps": True if latin else False,
                                 "stop": fold(term) in TOWN_STOP,
                                 "multi": len(term.split()) > 1})

    def _load_divisions(self):
        try:
            with gzip.open(_DIV_PATH, "rt", encoding="utf-8") as fh:
                rows = json.load(fh)["rows"]
        except Exception:                       # noqa: BLE001
            rows = []
        owners = {}
        for iso, _label, _lat, _lon, own, other, _ab, _po in rows:
            for n in own + other:
                owners.setdefault(fold(n), set()).add(iso)
        towns_elsewhere = {}
        if self.gaz is not None:
            for term, e in self.gaz.TABLE.items():
                if e[3] == 3:
                    towns_elsewhere[term] = e[5] if len(e) > 5 else None
        for iso, label, lat, lon, own, other, abbrev, postal in rows:
            if postal:
                self.div_by_postal[(iso, postal)] = (label, lat, lon)
            for n in own + other:
                key = fold(n)
                if key in self.country_names:
                    continue            # México the state is not Mexico the country
                scan = bool(_SCAN_SCRIPT.search(key))
                if (not scan and len(key) < 4) or (scan and len(key) < 2):
                    continue
                w = 0.0
                # only the name a country's own press uses can say which
                # country a story is about, and only if no other country has
                # a division of that name
                alone = (owners[key] == {iso} or
                         (iso in DIV_FEDERAL and owners[key] & DIV_FEDERAL == {iso}))
                if (n in own and iso in DIV_EVIDENCE and key not in DIV_WEAK and alone
                        and (len(key) >= 6 or " " in key or scan)):
                    elsewhere = towns_elsewhere.get(key)
                    if iso in DIV_FEDERAL or elsewhere in (None, iso):
                        w = 2.0
                self._add(n, {"kind": "division", "iso": iso, "label": label, "lat": lat,
                              "lon": lon, "w": w, "caps": not scan})
        for term, pay in self._gaz_div:
            if pay["iso"] not in owners.get(fold(term), ()):
                self._add(term, pay)
        for iso, label, lat, lon, own, other, abbrev, postal in rows:
            if iso == "US" and abbrev and abbrev.endswith(".") and abbrev not in US_ABBREV_SKIP:
                self._add(abbrev, {"kind": "division", "iso": iso, "label": label, "lat": lat,
                                   "lon": lon, "w": 2.0}, case=True)

    def _load_own(self):
        for iso, w, terms in CUES:
            for t in terms:
                self._add(t, {"kind": "cue", "iso": iso, "w": float(w)},
                          case=t.upper() == t and t.lower() != t)
        for iso, w, terms in COUNTRY_ALIASES:
            for t in terms:
                self._add(t, {"kind": "country", "iso": iso, "w": float(w)},
                          case=t.upper() == t and t.lower() != t)
        for iso, label, lat, lon, w, terms in SPOTS:
            for t in terms:
                self._add(t, {"kind": "spot", "iso": iso, "label": label, "lat": lat,
                              "lon": lon, "w": float(w)},
                          case=t.upper() == t and t.lower() != t)
        for rid, sid, label, lat, lon, terms in AREAS:
            for t in terms:
                self._add(t, {"kind": "area", "label": label, "lat": lat, "lon": lon,
                              "area": (rid, sid)})
        for t in MASKS:
            self._add(t, {"kind": "mask"})

    # ----------------------------------------------------------- matching
    @staticmethod
    def _right_edge(low, term, end):
        if end >= len(low) or not _wordch(low[end]):
            return True
        if not _INFLECTED.search(term):
            # a plain plural: Adivasis, Guatemalans, Lumads
            return (len(term) >= 5 and " " not in term and low[end] == "s"
                    and (end + 1 >= len(low) or not _wordch(low[end + 1])))
        tail = 0
        while end + tail < len(low) and _wordch(low[end + tail]):
            tail += 1
            if tail > _INFLECT_MAX:
                return False
        return True

    def _matches(self, raw, title_len):
        low = fold(raw)
        found = []
        for m in _TOKEN.finditer(low):
            bucket = self.by_first.get(m.group(0))
            if bucket is None and _INFLECTED.search(m.group(0)):
                word = m.group(0)
                for cut in range(1, _INFLECT_MAX + 1):
                    if len(word) - cut < 4:
                        break
                    bucket = self.by_first.get(word[:-cut])
                    if bucket:
                        break
            if not bucket:
                continue
            pos = m.start()
            if pos > 0 and _wordch(low[pos - 1]):
                continue
            seen = set()
            for term, exact, pay in bucket:
                end = pos + len(term)
                if not low.startswith(term, pos) or not self._right_edge(low, term, end):
                    continue
                if exact is not None and raw[pos:end] != exact:
                    continue
                caps = raw[pos:pos + 1].isupper()
                if pay.get("caps") and not caps:
                    continue
                if term in FIRST_NAMES and self._is_person(raw, end):
                    continue
                key = (end, pay["kind"], pay.get("iso"), pay.get("label"), pay.get("pid"),
                       pay.get("area"))
                if key in seen:
                    continue
                seen.add(key)
                found.append(self._make(pos, end, pay, low, title_len, caps))
        present = {k for k in (_script_key(c) for c in set(low)) if k}
        for sk in present:
            for term, pay in self.scan.get(sk, ()):
                pos = low.find(term)
                while pos >= 0:
                    end = pos + len(term)
                    ok = True
                    if sk in ("in", "ar") and len(term) < 6:
                        # short Indic and Arabic names need a clean left edge
                        ok = pos == 0 or not _wordch(low[pos - 1])
                    if sk == "in" and end < len(low) and unicodedata.category(low[end])[0] == "L":
                        ok = False
                    if ok:
                        found.append(self._make(pos, end, pay, low, title_len, True))
                        break
                    pos = low.find(term, pos + 1)

        # nothing inside a mask survives, and nothing inside a longer name
        masks = [(f.start, f.end) for f in found if f.kind == "mask"]
        spans = sorted({(f.start, f.end) for f in found})
        kept = []
        for f in found:
            if f.kind == "mask":
                continue
            if any(a <= f.start and f.end <= b for a, b in masks):
                continue
            if any(a <= f.start and f.end <= b and (b - a) > (f.end - f.start)
                   for a, b in spans):
                continue
            kept.append(f)
        return kept, low

    @staticmethod
    def _is_person(raw, end):
        nxt = re.match(r"\s+([^\W\d_]+)", raw[end:end + 40])
        if not nxt or not nxt.group(1)[:1].isupper():
            return False
        words = [w for w in _TOKEN.findall(raw[:200]) if len(w) >= 4]
        if not words:
            return False
        capped = sum(1 for w in words if w[:1].isupper())
        return capped / float(len(words)) < 0.6

    @staticmethod
    def _make(pos, end, pay, low, title_len, caps):
        f = Match(pos, end, pay["kind"], pay.get("iso"), pay.get("label"), pay.get("lat"),
                  pay.get("lon"), pay.get("pid"), pay.get("w", 0.0), pay.get("area"))
        f.title = pos < title_len
        window = " " + low[max(0, pos - _LOC_MAX):pos]
        f.scene = any(mark in window for mark in LOCATIVE)
        f.caps = caps
        if pay["kind"] == "town":
            # a town counts only where the text marks it as the scene, or its
            # name is more than one word; a lone capitalised word is too often
            # something else
            f.ok = bool(not pay.get("stop") and (f.scene or pay.get("multi")))
            f.w = 1.0 if (f.ok and f.scene) else 0.0
        return f

    # ---------------------------------------------------------- resolving
    def _country_point(self, iso):
        if iso in COUNTRY_POINT:
            return COUNTRY_POINT[iso]
        pids = [p for p in self.places_of.get(iso, []) if len(p) == 2]
        if pids and pids[0] in self.coords and len(_pid_isos(pids[0])) == 1:
            pt = self.locale.get(iso)
            return (pt[0] if pt else iso, self.coords[pids[0]][0], self.coords[pids[0]][1])
        pt = self.locale.get(iso)
        if pt:
            return (pt[0], pt[1], pt[2])
        return None

    def _nearest_place(self, iso, lat, lon):
        best, best_d = None, None
        for pid in self.places_of.get(iso, []):
            pt = self.coords.get(pid)
            if not pt:
                continue
            dlat = pt[0] - lat
            dlon = (pt[1] - lon) * math.cos(math.radians((pt[0] + lat) / 2.0))
            d = dlat * dlat + dlon * dlon
            if best_d is None or d < best_d:
                best, best_d = pid, d
        return best

    def place(self, title, snippet="", outlet="", lang=None, edition=None):
        """Resolve one story.

        Returns a dict: label, ll, approx, iso, regions, subs, places. ll is
        None when the story names no place and its outlet settles nothing.
        """
        title = title or ""
        snippet = snippet or ""
        outlet = (outlet or "").strip()
        # Google News repeats the headline in the snippet and appends the
        # outlet; neither is the story speaking
        title_c = title
        if len(outlet) > 2:
            for name in {outlet, re.sub(r"\s*\(.*?\)\s*$", "", outlet)}:
                if len(name) > 2:
                    snippet = re.sub(re.escape(name), " ", snippet, flags=re.I)
                    title_c = re.sub(r"\s*[-–|.:]*\s*" + re.escape(name) + r"\s*[-–|.:]*\s*",
                                     " ", title_c, flags=re.I)
            title_c = title_c.strip() or title
        if title_c and snippet.strip().lower().startswith(title_c.strip().lower()[:60]):
            snippet = snippet.strip()[len(title_c.strip()):]
        raw = title_c + " \n " + snippet
        title_len = len(title_c)

        found, low = self._matches(raw, title_len)

        if lang == "pt":
            for m in _BR_UF_RE.finditer(raw):
                div = self.div_by_postal.get(("BR", m.group(1)))
                if div:
                    f = Match(m.start(1), m.end(1), "division", "BR", div[0], div[1], div[2],
                              w=1.5)
                    f.title = m.start(1) < title_len
                    f.scene = True
                    found.append(f)

        regions, subs, places = [], [], []

        def file_pid(pid):
            rid, sid = self.pid_home[pid]
            if pid not in places:
                places.append(pid)
            if sid not in subs:
                subs.append(sid)
            if rid not in regions:
                regions.append(rid)

        # ---- 1. which country
        score, first = {}, {}
        for f in found:
            if not f.iso or f.w <= 0:
                continue
            gain = f.w * (2.0 if f.title else 1.0) + (0.5 if f.scene else 0.0)
            score[f.iso] = score.get(f.iso, 0.0) + gain
            if f.iso not in first or f.start < first[f.iso]:
                first[f.iso] = f.start
        areas = [f for f in found if f.kind == "area"]

        primary = None
        if score:
            best = max(score.values())
            # a hint alone (a people who live on both sides of a border, a
            # word two countries share) is not enough to pin a story
            if best >= 1.6:
                primary = min((iso for iso, s in score.items() if s >= best - 1e-9),
                              key=lambda iso: first[iso])

        result = {"label": None, "ll": None, "approx": False, "iso": None}

        # the taxonomy keeps every curated place the story names in the
        # country it is about, and any named outright in the headline
        for f in found:
            if f.pid and f.kind in ("place", "country"):
                if f.w >= 2.5 or (primary and primary in _pid_isos(f.pid)):
                    file_pid(f.pid)

        if primary:
            cands = []
            for f in found:
                if f.iso != primary or f.lat is None:
                    continue
                if f.kind == "town" and not f.ok:
                    continue
                if f.kind in ("cue", "country"):
                    continue
                cands.append(f)
            # a town and a state sharing a span is the state: Quebec, Oaxaca
            div_spans = {(f.start, f.end) for f in cands if f.kind == "division"}
            cands = [f for f in cands if not (f.kind == "town" and (f.start, f.end) in div_spans)]
            pick = None
            if cands:
                cands.sort(key=lambda f: (-_SPEC[f.kind], not f.title, not f.scene, f.start))
                pick = cands[0]
            amazon = any(a.label in ("Amazon Basin", "Amazon") for a in areas)
            if amazon and primary in AMAZON_PLACE and (pick is None or pick.kind == "place"):
                # the Amazon inside one country is that country's Amazon
                pid = AMAZON_PLACE[primary]
                pt = self.coords.get(pid)
                if pt:
                    result.update(label=self._label_of(pid), ll=[pt[0], pt[1]])
                    file_pid(pid)
            if result["ll"] is None and pick is not None:
                result.update(label=pick.label, ll=[pick.lat, pick.lon])
                if pick.pid:
                    file_pid(pick.pid)
                else:
                    mine = self.places_of.get(primary, [])
                    fixed = HOME_PLACE.get((primary, pick.label))
                    if fixed in self.pid_home:
                        file_pid(fixed)
                    elif len(mine) > 1 and not any(p in mine for p in places):
                        near = self._nearest_place(primary, pick.lat, pick.lon)
                        if near:
                            file_pid(near)
            if result["ll"] is None:
                cp = self._country_point(primary)
                if cp:
                    result.update(label=cp[0], ll=[cp[1], cp[2]])
            result["iso"] = primary
            home = self.iso_region.get(primary)
            if home:
                if home[0] not in regions:
                    regions.append(home[0])
                if home[1] and home[1] not in subs:
                    subs.append(home[1])
                only = self.places_of.get(primary, [])
                if len(only) == 1 and len(_pid_isos(only[0])) == 1 and only[0] not in places:
                    file_pid(only[0])

        if result["ll"] is None and areas:
            areas.sort(key=lambda f: (f.area == (None, None), not f.title, f.start))
            a = areas[0]
            result.update(label=a.label, ll=[a.lat, a.lon])
            if a.area and a.area[0]:
                if a.area[0] not in regions:
                    regions.append(a.area[0])
                if a.area[1] and a.area[1] not in subs:
                    subs.append(a.area[1])

        if result["ll"] is None and self.gaz is not None:
            # a body that stands for a jurisdiction: the UN, a national court
            iso = self._body(raw, low)
            if iso and iso in self.locale:
                pt = self.locale[iso]
                cp = self._country_point(iso) if len(iso) == 2 and iso in self.iso_region else None
                if cp:
                    result.update(label=cp[0], ll=[cp[1], cp[2]], iso=iso)
                else:
                    result.update(label=pt[0], ll=[pt[1], pt[2]], iso=iso)
                home = self.iso_region.get(iso)
                if home:
                    if home[0] not in regions:
                        regions.append(home[0])
                    if home[1] and home[1] not in subs:
                        subs.append(home[1])

        if result["ll"] is None:
            for label, lat, lon, terms in BODIES:
                if any(t in low for t in terms):
                    result.update(label=label, ll=[lat, lon])
                    break

        if result["ll"] is None:
            self._by_outlet(outlet, lang, edition, result, regions, subs, file_pid)

        if result["ll"] is not None:
            result["ll"] = [round(result["ll"][0], 4), round(result["ll"][1], 4)]
        result["regions"] = regions or ["unlocated"]
        result["subs"] = subs or ["unlocated"]
        result["places"] = places or ["unlocated"]
        return result

    def _by_outlet(self, outlet, lang, edition, result, regions, subs, file_pid):
        """Nothing in the story placed it. An outlet that belongs to one place
        (APTN, Radio Temuco, Libertad Oaxaca) places it there, approximately."""
        home_iso, pick = None, None
        lo = outlet.lower()
        for needle, iso in OUTLET_HOME:
            if needle in lo:
                home_iso = iso
                break
        if home_iso is None and outlet:
            found, _low = self._matches(outlet, len(outlet))
            named = [f for f in found if f.iso and f.lat is not None
                     and f.kind in ("town", "division", "spot", "country")]
            if named and len({f.iso for f in named}) == 1:
                named.sort(key=lambda f: (-_SPEC[f.kind], f.start))
                pick = named[0]
                home_iso = pick.iso
            else:
                isos = {f.iso for f in found if f.iso and f.w >= 2}
                if len(isos) == 1:
                    home_iso = isos.pop()
        if home_iso is None and lang in EDITION_LANGS and edition \
                and str(edition).upper() == EDITION_LANGS[lang]:
            home_iso = EDITION_LANGS[lang]
        if not home_iso:
            return
        if pick is not None and pick.kind != "country":
            result.update(label=pick.label, ll=[pick.lat, pick.lon], approx=True, iso=home_iso)
            mine = self.places_of.get(home_iso, [])
            if len(mine) > 1:
                near = self._nearest_place(home_iso, pick.lat, pick.lon)
                if near:
                    file_pid(near)
        else:
            cp = self._country_point(home_iso)
            if not cp:
                return
            result.update(label=cp[0], ll=[cp[1], cp[2]], approx=True, iso=home_iso)
        home = self.iso_region.get(home_iso)
        if home:
            if home[0] not in regions:
                regions.append(home[0])
            if home[1] and home[1] not in subs:
                subs.append(home[1])

    def _body(self, raw, low):
        """An institution or a currency mark standing in for its country."""
        hit = None
        for name, iso in (getattr(self.gaz, "INSTITUTIONS", {}) or {}).items():
            if name in ("high court", "the supreme court ruled"):
                continue                # every common-law country has one
            pos = low.find(name)
            if pos < 0 or (pos > 0 and _wordch(low[pos - 1])):
                continue
            end = pos + len(name)
            if end < len(low) and _wordch(low[end]):
                continue
            if hit is None or len(name) > len(hit[0]):
                hit = (name, iso)
        if hit:
            return hit[1]
        for mark, iso in (getattr(self.gaz, "MARKERS", {}) or {}).items():
            # two bare capitals ("RM", "Rp") turn up inside other words
            if (len(mark) >= 4 or not mark.strip().isalpha()) and mark in raw:
                return iso
        return None

    def _label_of(self, pid):
        return self._labels.get(pid)
