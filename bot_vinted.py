import json
import os
import random
import re
import time
import unicodedata
from datetime import datetime
from curl_cffi import requests

DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")

PRIX_MIN = 2
PRIX_MAX = 8                           # Budget max : 8 €
BRAND_IDS = ["12"]                     # 12 = Zara
SIZE_IDS = ["207", "208", "209"]       # S, M, L Homme
STATUS_IDS = ["6", "1", "2", "3"]      # Neuf avec/sans étiquette, Très bon état, Bon état
PAGES_PAR_RECHERCHE = 2                # Scanne 2 pages (jusqu'à 96 articles par mot-clé) pour capter tout le flux

# 14 recherches multilingues ciblées EXCLUSIVEMENT sur des hauts (pulls/sweats) à zip
# (Aucun scan à vide pour éviter que Vinted renvoie tout le catalogue jeans/t-shirts)
MOTS_CLES = [
    # International / Anglais (très utilisé en France et aux Pays-Bas)
    "quarter zip",
    "half zip",
    "1/4 zip",
    # Français
    "camionneur",
    "pull zip",
    "pull zippé",
    "sweat zip",
    "sweat col zippé",
    "demi zip",
    # Néerlandais / Belgique
    "trui rits",
    "sweater rits",
    # Espagnol (énorme stock Zara à moins de 8 €)
    "jersey cremallera",
    "sudadera cremallera",
    # Italien
    "felpa mezza zip",
    "maglione zip",
]

# 1) Expressions qui suffisent à elles seules à prouver que c'est un HAUT quarter-zip
EXPRESSIONS_QUARTER_DIRECTES = [
    "quarter zip", "quarter-zip", "quarterzip",
    "half zip", "half-zip", "halfzip",
    "1/4 zip", "1/4-zip",
    "camionneur", "troyer",
    "col zip", "col montant zip", "col a zip", "col demi",
    "halve rits", "ritskraag",
    "media cremallera", "cuello cremallera",
    "mezza zip", "collo zip",
    "meio fecho",
]

# 2) Mots prouvant que le vêtement est bien un PULL ou un SWEAT (et jamais un pantalon ou t-shirt)
MOTS_PULL_OU_SWEAT = [
    # FR
    "pull", "pulls", "pullover", "pull-over", "sweat", "sweatshirt", "sweat-shirt", "maille", "tricot",
    # EN
    "sweater", "jumper", "knit", "knitwear", "fleece",
    # NL
    "trui", "truien", "gebreid", "gebreide",
    # ES
    "jersey", "jerseis", "sudadera", "punto",
    # IT / PT / DE
    "felpa", "maglione", "maglia", "camisola", "blusao", "strickpullover",
]

# 3) Mots indiquant la présence du zip (combinés obligatoirement avec MOTS_PULL_OU_SWEAT si pas d'expression directe)
MOTS_ZIP = [
    "zip", "zippe", "zippee", "zipper", "1/4", "demi-zip", "demi zip", "mi-zip",
    "rits", "ritsje",                       # NL
    "cremallera",                           # ES
    "cerniera",                             # IT
    "fecho",                                # PT
    "reissverschluss",                      # DE
]

# 4) Liste noire stricte : bloque bas, t-shirts, vestes, gilets zip intégral, capuches, femmes/enfants et mauvaises couleurs
MOTS_BANNIS = [
    # Bas (Jeans, pantalons, shorts, joggings) -> bloque FR/EN/NL/ES/IT
    "jean", "jeans", "denim", "pantalon", "pants", "trousers", "cargo", "chino", "slim", "skinny", "straight",
    "jogging", "jogger", "tracksuit", "survêtement", "survetement", "legging", "short", "shorts
