import json
import os
import random
import time
from datetime import datetime
from curl_cffi import requests

# Récupération automatique du Webhook depuis le coffre-fort GitHub
DISCORD_WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL", "")

MOTS_CLES = [
    "quarter zip",
    "col camionneur",
    "col zippé",
    "demi zip"
]

PRIX_MIN = 2
PRIX_MAX = 10
BRAND_IDS = ["12"]                     # 12 = Zara
SIZE_IDS = ["207", "208", "209"]       # S, M, L Homme
STATUS_IDS = ["6", "1", "2", "3"]      # Neuf avec/sans étiquette, Très bon état, Bon état

MOTS_BANNIS = [
    "femme", "woman", "women", "fille", "girl",
    "kids", "kid", "enfant", "enfants", "junior", "garçon", "ans",
    "crop", "cropped", "court",
    "trou", "troué", "tache", "taché", "déchiré", "abîmé", "défaut"
]

FICHIER_MEMOIRE = "seen_items.json"

def charger_annonces_vues():
    if os.path.exists(FICHIER_MEMOIRE):
        try:
            with open(FICHIER_MEMOIRE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()

def sauvegarder_annonces_vues(seen_ids):
    liste_recente = list(seen_ids)[-3000:]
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
        "attribute_ids[brand]": ",".join(BRAND_IDS),
        "attribute_ids[size]": ",".join(SIZE_IDS),
        "attribute_ids[status]": ",".join(STATUS_IDS),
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

def contient_mot_banni(titre):
    titre_lower = titre.lower()
    return any(mot in titre_lower for mot in MOTS_BANNIS)

def extraire_montant(valeur):
    if isinstance(valeur, dict):
        return valeur.get("amount") or valeur.get("value")
    return valeur

def envoyer_discord(item, mot_cle):
    titre = item.get("title") or "Article Zara"
    url_annonce = item.get("url") or item.get("path") or f"https://www.vinted.fr/items/{item.get('id')}"
    if str(url_annonce).startswith("/"):
        url_annonce = f"https://www.vinted.fr{url_annonce}"

    prix = extraire_montant(item.get("price")) or item.get("price_amount") or "?"
    prix_total = (
        extraire_montant(item.get("total_item_price"))
        or extraire_montant(item.get("total_price"))
        or extraire_montant(item.get("totalPrice"))
        or item.get("total_price_amount")
    )

    taille_raw = item.get("size_title") or item.get("size") or "Non précisée"
    taille = taille_raw.get("title", "Non précisée") if isinstance(taille_raw, dict) else taille_raw
    etat = item.get("status") or item.get("condition") or "Non précisé"

    marque_raw = item.get("brand_title") or item.get("brand") or "Zara"
    marque = marque_raw.get("title", "Zara") if isinstance(marque_raw, dict) else marque_raw

    photo_url = None
    if isinstance(item.get("photo"), dict):
        photo_url = item["photo"].get("url") or item["photo"].get("full_size_url")
    elif isinstance(item.get("photos"), list) and item["photos"]:
        first_photo = item["photos"][0]
        if isinstance(first_photo, dict):
            photo_url = first_photo.get("url") or first_photo.get("full_size_url")
    elif item.get("photo_url"):
        photo_url = item.get("photo_url")

    affichage_prix = f"**{prix} €**"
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
            {"name": "🏷️ Marque", "value": str(marque), "inline": True},
            {"name": "🔎 Recherche", "value": f"`{mot_cle}`", "inline": True},
        ],
        "footer": {
            "text": f"Cloud Bot • Détecté à {datetime.now().strftime('%H:%M:%S')}"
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

            if contient_mot_banni(titre):
                continue

            if not premier_lancement:
                print(f"✅ Nouvelle annonce : {titre}")
                envoyer_discord(item, mot_cle)
                nouveautes += 1
                time.sleep(1.5)

        time.sleep(random.uniform(2, 4))

    sauvegarder_annonces_vues(seen_ids)

    if premier_lancement:
        requests.post(
            DISCORD_WEBHOOK_URL,
            json={"username": "Vinted Zara Cloud", "content": "☁️ **Bot Cloud GitHub activé !** Vous pouvez éteindre votre PC, la surveillance tourne 24h/24."},
            timeout=10
        )
        print(f"Initialisation terminée ({len(seen_ids)} annonces mémorisées).")
    else:
        print(f"Scan terminé ({nouveautes} nouveauté(s)).")

if __name__ == "__main__":
    main()
