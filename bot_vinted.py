import json
import os
import random
import re
import time
import unicodedata
from datetime import datetime
from curl_cffi import requests

# Récupération automatique du Webhook depuis le coffre-fort GitHub
DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")

# Recherches multilingues (FR + EN + NL + ES + IT, tous achetable depuis Vinted France)
MOTS_CLES = [
    "quarter zip",
    "half zip",
    "pull col camionneur",
    "sweat col zippé",
    "trui halve rits",         # Néerlandais (pull demi-zip)
    "sweater rits",            # Néerlandais (sweat zippé)
    "media cremallera",        # Espagnol (Zara Espagne = très gros volume à petit prix)
    "mezza zip"                # Italien
]

PRIX_MIN = 2
PRIX_MAX = 8                           # Maximum 8 €
BRAND_IDS = ["12"]                     # 12 = Zara
CATALOG_IDS = ["79"]                   # 79 = Sweats et pulls Homme uniquement
SIZE_IDS = ["207", "208", "209"]       # S, M, L Homme
STATUS_IDS = ["6", "1", "2", "3"]      # Neuf avec/sans étiquette, Très bon état, Bon état

# Couleurs Vinted : 1=Noir, 3=Gris, 4=Beige, 12=Blanc, 20=Crème/Écru, 27=Bleu marine
COLOR_IDS = ["1", "3", "4", "12", "20", "27"]

# Expressions validant un col 1/4 zip dans TOUTES les langues (FR, EN, NL, ES, IT, PT, DE)
EXPRESSIONS_OBLIGATOIRES = [
    # International / Anglais
    "quarter zip", "quarter-zip", "quarterzip", "1/4 zip", "1/4-zip", "1/4",
    "half zip", "half-zip", "halfzip",
    # Français
    "camionneur", "demi zip", "demi-zip", "mi zip", "mi-zip", "col zip", "col montant zip",
    # Néerlandais / Flamand
    "halve rits", "korte rits", "ritskraag", "kraag met rits", "met rits", "zip trui", "rits trui",
    # Espagnol
    "media cremallera", "cuello cremallera", "cuello con cremallera", "cremallera pecho",
    # Italien
    "mezza zip", "collo zip", "collo con zip", "zip corta",
    # Portugais & Allemand
    "meio fecho", "fecho na gola", "halber reissverschluss", "troyer"
]

# Liste noire multilingue (Manteaux, zips intégraux, capuches, femmes, enfants, défauts, couleurs vives)
MOTS_BANNIS = [
    # Manteaux, vestes & gilets à zip intégral (FR/EN/NL/ES/IT)
    "parka", "manteau", "doudoune", "blouson", "veste", "bomber", "trench", "anorak",
    "coupe-vent", "coupe vent", "matelasse", "matelassee", "fourrure", "cardigan", "gilet",
    "sans manche", "sans manches", "full zip", "full-zip", "jacket", "coat", "puffer", "windbreaker",
    "jas", "winterjas", "zomerjas", "gewatteerd", "bodywarmer",          # NL manteaux/vestes
    "chaqueta", "abrigo", "cazadora", "chaleco", "plumifero",            # ES manteaux/vestes
    "giacca", "giubbotto", "cappotto", "piumino",                        # IT manteaux/vestes
    # Capuches et hors-catégorie
    "capuche", "hoodie", "capuchon", "capucha", "cappuccio",
    "chemise", "surchemise", "overhemd", "camisa", "camicia",
    "pantalon", "jean", "broek", "jogging", "short", "robe", "jupe",
    # Femme & Enfant (FR/EN/NL/ES/IT)
    "femme", "woman", "women", "fille", "girl", "dames", "vrouw", "meisje", "mujer", "chica", "donna",
    "kids", "kid", "enfant", "enfants", "junior", "garcon", "bebe",
    "kinderen", "kind", "jongen", "jongens", "nino", "ninos", "bambino",
    "crop", "cropped",
    # Défauts (FR/EN/NL/ES/IT)
    "trou", "troue", "tache", "tachee", "dechire", "abime",
    "hole", "stain", "vlek", "vlekje", "gat", "gaatje", "mancha", "roto", "macchia", "buco",
    # Couleurs vives exclues (on ne garde que Noir, Blanc/Écru, Beige, Gris, Bleu marine)
    "rouge", "red", "rood", "rojo", "rosso",
    "rose", "pink", "roze", "rosa",
    "jaune", "yellow", "geel", "amarillo", "giallo",
    "orange", "oranje", "naranja", "arancione",
    "vert", "green", "groen", "verde", "kaki", "khaki",
    "violet", "purple", "paars", "lila", "morado", "viola",
    "bleu ciel", "turquoise", "lichtblauw", "celeste", "fluo", "multicolore", "multicolor"
]

FICHIER_MEMOIRE = "seen_items.json"

def normaliser_texte(texte):
    """Passe en minuscules et retire les accents (é->e, ü->u, ñ->n) dans toutes les langues."""
    texte = (texte or "").lower()
    texte = unicodedata.normalize("NFD", texte)
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")

def article_valide(titre):
    t = normaliser_texte(titre)

    # 1. Rejeter les tailles enfants par âge en FR/NL/ES/IT/EN ("12 ans", "12 jaar", "12 anos", "12 anni", "12y")
    if re.search(r"\b\d{1,2}\s*(ans|jaar|jaren|anos|anni|years|yrs)\b", t):
        return False
    # Rejeter les tailles enfants en centimètres ("140 cm", "152cm", "164 cm") très courantes aux Pays-Bas
    if re.search(r"\b(116|122|128|134|140|146|152|158|164|170)\s*(cm)?\b", t):
        return False

    # 2. Rejeter si un mot banni est présent
    for mot in MOTS_BANNIS:
        mot_norm = normaliser_texte(mot)
        if re.search(r"\b" + re.escape(mot_norm) + r"\b", t):
            return False

    # 3. Vérifier la présence d'un terme quarter-zip / demi-zip dans n'importe quelle langue
    if not any(expr in t for expr in EXPRESSIONS_OBLIGATOIRES):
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
    liste_recente = list(seen_ids)[-3500:]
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

def chercher_articles(session, cookie_header, mot_cle):
    url = "https://api.vinted.fr/svc-catalogue/items"
    params = {
        "page": "1",
        "per_page": "24",
        "search_text": mot_cle,
        "currency": "EUR",
        "price_from": str(PRIX_MIN),
        "price_to": str(PRIX_MAX),
        "order": "newest_first",
        "catalog_ids": ",".join(CATALOG_IDS),
        "color_ids": ",".join(COLOR_IDS),
        "attribute_ids[brand]": ",".join(BRAND_IDS),
        "attribute_ids[size]": ",".join(SIZE_IDS),
        "attribute_ids[status]": ",".join(STATUS_IDS),
        "attribute_ids[color]": ",".join(COLOR_IDS),
    }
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
        print(f"[!] Erreur API ({resp.status_code}) sur '{mot_cle}'")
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

def envoyer_discord(item, mot_cle):
    titre = item.get("title") or "Quarter-zip Zara"
    url_annonce = item.get("url") or item.get("path") or f"https://www.vinted.fr/items/{item.get('id')}"
    if str(url_annonce).startswith("/"):
        url_annonce = f"https://www.vinted.fr{url_annonce}"

    prix = extraire_montant(item.get("price")) or item.get("price_amount")
    try:
        if prix is not None and float(str(prix).replace(",", ".")) > PRIX_MAX:
            return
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
    couleur = extraire_attribut_vinted(
        item, ["color", "color1"], nom_attribut="color", defaut="Neutre (Noir/Blanc/Gris/Beige/Marine)"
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
        "color": 0x09B1BA,
        "fields": [
            {"name": "💰 Prix", "value": affichage_prix, "inline": True},
            {"name": "📏 Taille", "value": str(taille), "inline": True},
            {"name": "✨ État", "value": str(etat), "inline": True},
            {"name": "🎨 Couleur", "value": str(couleur), "inline": True},
            {"name": "🌍 Mot-clé", "value": f"`{mot_cle}`", "inline": True},
        ],
        "footer": {
            "text": f"Zara Max {PRIX_MAX}€ (FR/NL/ES/IT) • Détecté à {datetime.now().strftime('%H:%M:%S')}"
        }
    }

    if photo_url:
        embed["image"] = {"url": photo_url}

    requests.post(
        DISCORD_WEBHOOK_URL,
        json={"username": "Vinted Zara Cloud", "embeds": [embed]},
        timeout=10
    )

def main():
    if not DISCORD_WEBHOOK_URL:
        print("❌ ERREUR : Le secret DISCORD_WEBHOOK_URL est introuvable dans GitHub !")
        return

    seen_ids = charger_annonces_vues()
    premier_lancement = (len(seen_ids) == 0)

    session, cookie_header = creer_session_vinted()
    nouveautes = 0

    for mot_cle in MOTS_CLES:
        items = chercher_articles(session, cookie_header, mot_cle)
        for item in reversed(items):
            item_id = str(item.get("id", ""))
            if not item_id or item_id in seen_ids:
                continue

            seen_ids.add(item_id)
            titre = item.get("title", "")

            if not article_valide(titre):
                continue

            if not premier_lancement:
                print(f"✅ Quarter-zip valide trouvé : {titre} [{mot_cle}]")
                envoyer_discord(item, mot_cle)
                nouveautes += 1
                time.sleep(1.5)

        time.sleep(random.uniform(2, 4))

    sauvegarder_annonces_vues(seen_ids)

    if premier_lancement:
        requests.post(
            DISCORD_WEBHOOK_URL,
            json={
                "username": "Vinted Zara Cloud",
                "content": f"🌍 **Filtre Multilingue (FR/NL/ES/IT) + 5 Couleurs activé !** Budget max : {PRIX_MAX} €."
            },
            timeout=10
        )
        print(f"Initialisation terminée ({len(seen_ids)} annonces mémorisées).")
    else:
        print(f"Scan terminé ({nouveautes} nouveauté(s)).")

if __name__ == "__main__":
    main()
