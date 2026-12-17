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
    "jogging", "jogger", "tracksuit", "survêtement", "survetement", "legging", "short", "shorts", "bermuda",
    "broek", "spijkerbroek", "joggingbroek", "korte broek",             # NL bas
    "vaquero", "vaqueros", "pantalones", "chandal",                     # ES bas
    "pantalone", "pantaloni", "tuta",                                   # IT bas
    # T-shirts, polos, chemises, sous-vêtements, chaussures, accessoires
    "t-shirt", "tshirt", "tee-shirt", "tee shirt", "tee", "polo", "debardeur", "tank",
    "chemise", "surchemise", "shirt", "overshirt", "overhemd", "camisa", "camiseta", "camicia", "maglietta",
    "robe", "jupe", "dress", "skirt", "jurk", "rok", "vestido", "falda",
    "chaussure", "basket", "sneakers", "bottines", "sac", "ceinture", "casquette", "bonnet",
    # Manteaux, vestes & gilets ouverts (full zip)
    "parka", "manteau", "doudoune", "blouson", "veste", "bomber", "trench", "anorak", "blazer", "costume",
    "coupe-vent", "coupe vent", "matelasse", "matelassee", "fourrure", "cuir", "similicuir", "daim",
    "cardigan", "gilet", "sans manche", "sans manches", "full zip", "full-zip", "zip integral", "entièrement zippé",
    "jacket", "coat", "puffer", "windbreaker", "waistcoat", "zip hoodie", "zip-up", "zip up",
    "jas", "winterjas", "zomerjas", "tussenjas", "bodywarmer", "vestje",
    "chaqueta", "abrigo", "cazadora", "chaleco", "rebeca", "americana", "plumifero",
    "giacca", "giubbotto", "cappotto", "piumino", "smanicato",
    # Capuches (les vrais quarter-zips n'ont pas de capuche)
    "capuche", "hoodie", "hooded", "hood", "capuchon", "capucha", "con capucha", "cappuccio",
    # Femme & Enfant
    "femme", "woman", "women", "ladies", "fille", "girl", "dames", "vrouw", "meisje", "mujer", "chica", "donna", "ragazza",
    "kids", "kid", "enfant", "enfants", "junior", "garcon", "bebe", "baby",
    "kinderen", "kind", "jongen", "jongens", "nino", "ninos", "bambino", "ragazzo",
    "crop", "cropped",
    # Défauts
    "trou", "troue", "tache", "tachee", "dechire", "abime", "zip casse", "fermeture cassee",
    "hole", "stain", "vlek", "gat", "mancha", "roto", "macchia", "buco",
    # Couleurs exclues (on ne garde QUE Noir et Bleu Marine)
    "blanc", "blanche", "white", "wit", "blanco", "bianco", "ecru", "creme", "cream", "ivoire", "off-white", "off white",
    "beige", "camel", "sable", "sand", "taupe", "marron", "brun", "brown", "bruin", "cafe", "chocolat", "marrone",
    "gris", "grise", "grey", "gray", "grijs", "grigio",
    "bleu ciel", "bleu clair", "bleu roi", "bleu electrique", "turquoise", "cyan", "azur", "pastel",
    "light blue", "sky blue", "royal blue", "baby blue", "lichtblauw", "helderblauw", "azul claro", "azul cielo", "celeste", "azzurro",
    "rouge", "red", "rood", "rojo", "rosso", "bordeaux", "burgundy", "grenat",
    "rose", "pink", "roze", "rosa", "fuchsia",
    "jaune", "yellow", "geel", "amarillo", "giallo", "moutarde",
    "orange", "oranje", "naranja", "arancione", "corail",
    "vert", "green", "groen", "verde", "kaki", "khaki", "olive",
    "violet", "purple", "paars", "lila", "morado", "viola", "mauve",
    "fluo", "multicolore", "multicolor",
]

# Catégories Vinted interdites si l'API renvoie le catalog_id de l'article (pantalons, t-shirts, manteaux, femmes, enfants)
CATEGORIES_INTERDITES_NOMS = [
    "jean", "pantalon", "short", "t-shirt", "chemise", "veste", "manteau", "blouson",
    "parka", "costume", "chaussure", "accessoire", "femme", "enfant", "fille", "garcon"
]

FICHIER_MEMOIRE = "seen_items.json"

def normaliser_texte(texte):
    texte = (texte or "").lower()
    texte = unicodedata.normalize("NFD", texte)
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")

def contient_mot_entier(texte_norm, liste_mots):
    for mot in liste_mots:
        mot_norm = normaliser_texte(mot)
        if re.search(r"(?<![a-z0-9])" + re.escape(mot_norm) + r"(?![a-z0-9])", texte_norm):
            return True
    return False

def couleur_est_noire_ou_marine(item, titre_norm):
    """Accepte Noir, Bleu marine (ou non renseigné si aucune couleur interdite n'est détectée), rejette le reste."""
    couleur_brute = ""
    for cle in ("color", "color1", "color_title"):
        val = item.get(cle)
        if isinstance(val, dict):
            couleur_brute = val.get("title") or val.get("label") or val.get("value") or ""
        elif isinstance(val, str):
            couleur_brute = val
        if couleur_brute:
            break

    if not couleur_brute and isinstance(item.get("attributes"), list):
        for attr in item["attributes"]:
            if isinstance(attr, dict) and attr.get("code") == "color":
                couleur_brute = str(attr.get("value") or attr.get("title") or "")
                break

    c_norm = normaliser_texte(couleur_brute)

    # Si Vinted fournit explicitement la couleur de la fiche, on vérifie qu'elle est Noire ou Bleu/Marine
    if c_norm:
        mots_ok = [
            "noir", "black", "zwart", "negro", "nero", "preto", "schwarz",
            "marine", "navy", "bleu fonce", "dark blue", "donkerblauw", "azul marino", "blu scuro",
            "bleu", "blue", "blauw", "azul", "blu"
        ]
        mots_ko = [
            "ciel", "clair", "light", "turquoise", "roi", "electrique", "celeste", "azzurro", "licht",
            "blanc", "white", "wit", "gris", "grey", "grijs", "beige", "marron", "brown", "vert", "green",
            "rouge", "red", "rose", "pink", "jaune", "yellow", "orange", "violet", "kaki", "ecru", "creme", "bordeaux"
        ]
        if any(ko in c_norm for ko in mots_ko):
            return False, couleur_brute
        if any(ok in c_norm for ok in mots_ok):
            return True, couleur_brute
        return False, couleur_brute

    # Si le vendeur n'a pas rempli la couleur Vinted : on accepte si le titre mentionne noir/marine
    # (ou si aucune autre couleur n'a été bannie dans le titre, car les pulls sombres Zara sont majoritairement noirs/marine)
    mots_titre_ok = [
        "noir", "noire", "black", "zwart", "zwarte", "negro", "nero", "preto", "schwarz",
        "marine", "navy", "bleu fonce", "dark blue", "donkerblauw", "azul marino", "blu scuro"
    ]
    if contient_mot_entier(titre_norm, mots_titre_ok):
        return True, "Noir / Bleu marine"

    # Si aucune couleur n'est indiquée nulle part, on laisse quand même passer ?
    # Non : vous voulez UNIQUEMENT noir et bleu marine -> si pas de couleur API, on exige noir/marine ou on filtre via color_ids
    return True, "Noir / Bleu marine (selon filtre)"

def article_est_un_vrai_quarter_zip(item):
    titre = item.get("title") or ""
    t = normaliser_texte(titre)
    if not t:
        return False

    # 1. Vérifier la catégorie renvoyée par l'objet item (si présente) pour bloquer jeans/t-shirts
    cat_texte = ""
    for cle in ("catalog_title", "category", "category_title", "url", "path"):
        v = item.get(cle)
        if isinstance(v, str):
            cat_texte += " " + normaliser_texte(v)
    if contient_mot_entier(cat_texte, CATEGORIES_INTERDITES_NOMS):
        return False

    # 2. Bloquer les tailles enfants (âges et centimètres FR/NL/ES/IT/EN)
    if re.search(r"\b\d{1,2}\s*(ans|jaar|jaren|anos|anni|years|yrs)\b", t):
        return False
    if re.search(r"\b(110|116|122|128|134|140|146|152|158|164|170)\s*(cm)?\b", t):
        return False
    # Bloquer les tailles de pantalons US/EU (ex: W30, W32, 38, 40, 42 souvent écrites sur les jeans)
    if re.search(r"\bw\d{2}\b", t):
        return False

    # 3. Bloquer immédiatement tout mot de la liste noire (jeans, t-shirts, vestes, gilets, capuches, mauvaises couleurs)
    if contient_mot_entier(t, MOTS_BANNIS):
        return False

    # 4. VALIDATION POSITIVE OBLIGATOIRE :
    # Soit le titre contient une expression explicite de quarter-zip ("quarter zip", "half zip", "camionneur", "halve rits", "media cremallera"...)
    a_expression_directe = any(normaliser_texte(expr) in t for expr in EXPRESSIONS_QUARTER_DIRECTES)

    # Soit le titre contient OBLIGATOIREMENT un mot de PULL/SWEAT ("pull", "sweat", "trui", "jersey", "sudadera", "felpa"...)
    # ET un mot de ZIP ("zip", "zippé", "rits", "cremallera"...)
    est_pull_ou_sweat = contient_mot_entier(t, MOTS_PULL_OU_SWEAT)
    a_un_zip = contient_mot_entier(t, MOTS_ZIP)

    if not (a_expression_directe or (est_pull_ou_sweat and a_un_zip)):
        return False

    return True

def charger_annonces_vues():
    if os.path.exists(FICHIER_MEMOIRE):
        try:
            with open(FICHIER_MEMOIRE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()

def sauvegarder_annonces_vues(seen_ids):
    liste_recente = list(seen_ids)[-5000:]
    with open(FICHIER_MEMOIRE, "w", encoding="utf-8") as f:
        json.dump(liste_recente, f)

def creer_session_vinted():
    session = requests.Session(impersonate="chrome124")
    session.get(
        "https://www.vinted.fr/404",
        headers={"Accept-Language": "fr-FR,fr;q=0.9"},
        timeout=15
    )
    cookies_dict = session.cookies.get_dict()
    if not cookies_dict:
        session.get("https://www.vinted.fr", timeout=15)
        cookies_dict = session.cookies.get_dict()

    cookie_header = "; ".join(f"{k}={v}" for k, v in cookies_dict.items())
    return session, cookie_header

def chercher_articles(session, cookie_header, mot_cle, page=1):
    url = "https://api.vinted.fr/svc-catalogue/items"
    # On filtre côté API sur Zara + Prix 2-8€ + Tailles S/M/L + États + Couleurs Noir(1), Bleu(9), Marine(27)
    # Et catalog_id=79 (Sweats & pulls Homme au singulier ET au format officiel)
    params = [
        ("page", str(page)),
        ("per_page", "48"),
        ("search_text", mot_cle),
        ("currency", "EUR"),
        ("price_from", str(PRIX_MIN)),
        ("price_to", str(PRIX_MAX)),
        ("order", "newest_first"),
        ("catalog_id", "79"),
        ("catalog_ids", "79"),
        ("attribute_ids[brand]", ",".join(BRAND_IDS)),
        ("attribute_ids[size]", ",".join(SIZE_IDS)),
        ("attribute_ids[status]", ",".join(STATUS_IDS)),
        ("attribute_ids[color]", "1,9,27"),
    ]
    for b in BRAND_IDS:
        params.append(("brand_ids[]", b))
    for s in SIZE_IDS:
        params.append(("size_ids[]", s))
    for st in STATUS_IDS:
        params.append(("status_ids[]", st))
    for c in ("1", "9", "27"):
        params.append(("color_ids[]", c))

    headers = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "fr-FR,fr;q=0.9",
        "Locale": "fr-FR",
        "Platform": "web",
        "X-Next-App": "marketplace-web",
        "Origin": "https://www.vinted.fr",
        "Referer": "https://www.vinted.fr/",
    }
    if cookie_header:
        headers["Cookie"] = cookie_header

    resp = session.get(url, params=params, headers=headers, timeout=15)

    if resp.status_code == 200:
        data = resp.json()
        items = (
            data.get("items")
            or data.get("catalogue_items")
            or (data.get("data", {}).get("items") if isinstance(data.get("data"), dict) else None)
            or []
        )
        return items
    else:
        print(f"[!] Erreur API ({resp.status_code}) sur '{mot_cle}' p.{page}")
        return []

def extraire_montant(valeur):
    if isinstance(valeur, dict):
        return valeur.get("amount") or valeur.get("value")
    return valeur

def extraire_attribut_vinted(item, cles_possibles, nom_attribut=None, defaut="Non précisé"):
    for cle in cles_possibles:
        val = item.get(cle)
        if isinstance(val, dict):
            texte = val.get("title") or val.get("label") or val.get("value")
            if texte:
                return texte
        elif isinstance(val, str) and val.strip():
            return val.strip()

    attributs = item.get("attributes")
    if nom_attribut and isinstance(attributs, list):
        for attr in attributs:
            if isinstance(attr, dict) and attr.get("code") == nom_attribut:
                return attr.get("value") or attr.get("title") or defaut
    return defaut

def verifier_marque_zara(item):
    """Sécurité au cas où l'API renverrait une autre marque avec 'Zara' dans la description."""
    marque = extraire_attribut_vinted(item, ["brand_title", "brand"], nom_attribut="brand", defaut="Zara")
    return "zara" in normaliser_texte(marque)

def envoyer_discord(item, mot_cle, couleur_affichee):
    titre = item.get("title") or "Quarter-zip Zara"
    url_annonce = item.get("url") or item.get("path") or f"https://www.vinted.fr/items/{item.get('id')}"
    if str(url_annonce).startswith("/"):
        url_annonce = f"https://www.vinted.fr{url_annonce}"

    prix = extraire_montant(item.get("price")) or item.get("price_amount")
    try:
        if prix is not None and float(str(prix).replace(",", ".")) > PRIX_MAX:
            return False
    except ValueError:
        pass

    prix_affiche = prix or "?"
    prix_total = (
        extraire_montant(item.get("total_item_price"))
        or extraire_montant(item.get("total_price"))
        or extraire_montant(item.get("totalPrice"))
        or item.get("total_price_amount")
    )

    taille = extraire_attribut_vinted(
        item, ["size_title", "size", "item_box_size"], nom_attribut="size", defaut="S / M / L"
    )
    etat = extraire_attribut_vinted(
        item, ["status", "condition", "status_title"], nom_attribut="status", defaut="Bon / Très bon état"
    )

    photo_url = None
    if isinstance(item.get("photo"), dict):
        photo_url = item["photo"].get("url") or item["photo"].get("full_size_url")
    elif isinstance(item.get("photos"), list) and item["photos"]:
        first_photo = item["photos"][0]
        if isinstance(first_photo, dict):
            photo_url = first_photo.get("url") or first_photo.get("full_size_url")
    elif item.get("photo_url"):
        photo_url = item.get("photo_url")

    affichage_prix = f"**{prix_affiche} €**"
    if prix_total:
        affichage_prix += f" *(~{prix_total} € avec frais)*"

    embed = {
        "title": f"👕 {titre}",
        "url": url_annonce,
        "color": 0x0F172A,
        "fields": [
            {"name": "💰 Prix", "value": affichage_prix, "inline": True},
            {"name": "📏 Taille", "value": str(taille), "inline": True},
            {"name": "✨ État", "value": str(etat), "inline": True},
            {"name": "🎨 Couleur", "value": str(couleur_affichee), "inline": True},
            {"name": "🔎 Mot-clé", "value": f"`{mot_cle}`", "inline": True},
        ],
        "footer": {
            "text": f"Zara Quarter-Zip Noir/Marine (Max {PRIX_MAX}€) • {datetime.now().strftime('%H:%M:%S')}"
        }
    }

    if photo_url:
        embed["image"] = {"url": photo_url}

    r = requests.post(
        DISCORD_WEBHOOK_URL,
        json={"username": "Vinted Zara Cloud", "embeds": [embed]},
        timeout=10
    )
    return r.status_code in (200, 204)

def main():
    if not DISCORD_WEBHOOK_URL:
        print("❌ ERREUR : Le secret DISCORD_WEBHOOK_URL est introuvable dans GitHub !")
        return

    seen_ids = charger_annonces_vues()
    premier_lancement = (len(seen_ids) == 0)

    session, cookie_header = creer_session_vinted()
    nouveautes = 0
    rejetes = 0

    for mot_cle in MOTS_CLES:
        for page in range(1, PAGES_PAR_RECHERCHE + 1):
            items = chercher_articles(session, cookie_header, mot_cle, page=page)
            if not items:
                break

            for item in reversed(items):
                item_id = str(item.get("id", ""))
                if not item_id or item_id in seen_ids:
                    continue

                seen_ids.add(item_id)

                if not verifier_marque_zara(item):
                    rejetes += 1
                    continue

                if not article_est_un_vrai_quarter_zip(item):
                    rejetes += 1
                    continue

                titre_norm = normaliser_texte(item.get("title", ""))
                ok_couleur, couleur_label = couleur_est_noire_ou_marine(item, titre_norm)
                if not ok_couleur:
                    rejetes += 1
                    continue

                if not premier_lancement:
                    print(f"✅ Quarter-zip valide : {item.get('title')} [{mot_cle} p.{page}]")
                    if envoyer_discord(item, mot_cle, couleur_label):
                        nouveautes += 1
                    time.sleep(1.2)

            # Si la page contient moins de 40 résultats, inutile de demander la page 2
            if len(items) < 40:
                break
            time.sleep(random.uniform(0.8, 1.5))

        time.sleep(random.uniform(1.2, 2.2))

    sauvegarder_annonces_vues(seen_ids)
    print(f"Scan terminé : {nouveautes} vrai(s) quarter-zip(s) envoyé(s), {rejetes} hors-sujet filtrés.")

if __name__ == "__main__":
    main()
