#!/usr/bin/env python3
"""Met à jour le catalogue du site « Suivi enchères auto ».

Usage :
  python3 maj_encans.py OUT_DIR --liens
    Pour le site public (GitHub Pages) : écrit OUT_DIR/lots.json ; les photos
    restent sur les sites des encans (liens directs, rien n'est copié).
    Si un encan ne répond pas, ses lots de la mise à jour précédente
    (OUT_DIR/lots.json) sont repris. Avec Pillow, crée aussi une vignette
    légère de la 1re photo de chaque lot dans OUT_DIR/vignettes/ (les photos
    originales pèsent jusqu'à 6 Mo) ; les vignettes déjà faites sont gardées,
    celles des lots disparus sont effacées. Fait aussi une copie légère
    (1600 x 1200) de chaque photo dans OUT_DIR/vues/ pour la visionneuse.
    Avec GITHUB_OUTPUT, écrit
    change=oui|non (les lots ou les encans ont-ils changé ?). MAJ_AUTO : texte
    affiché sur le site, par exemple « toutes les 2 heures ».
  python3 maj_encans.py OUT_DIR [EXISTING_PATHS_FILE]
    Pour l'artefact Claude : télécharge les nouvelles photos dans
    OUT_DIR/photos/ et écrit OUT_DIR/publish.json =
    {"files":[{"as","path"}], "remove":[...]}. EXISTING_PATHS_FILE : un chemin
    servi par ligne (sortie de list_files), pour ne pas retélécharger les
    photos déjà publiées et retirer les vieilles.
  python3 maj_encans.py photo OUT_DIR LOT_ID N URL
    Télécharge une photo (pour un lot ajouté à la main).

Atlas : pour chaque lot, lien, fin du lot, lieu (champ « Location »),
moteur, transmission et autres champs, description nettoyée, raison de la
vente et signaux (VGA, reconstruit...) repérés dans le texte. Pour chaque
encan : date d'ouverture des mises et conditions (barème de prime, frais
fixes, frais de carte, mises du vendeur) lues dans les conditions.

Paquette : chaque lot de la page des enchères (encan simultané en voies :
le premier de chaque voie est « sur le block », les autres attendent leur
tour) et sa fiche : entrepôt et adresse, caractéristiques, constat d'état
(témoins, dommages, problèmes mécaniques), frais annoncés sur le lot (ex.
clé), rapport CARFAX et fiche PDF fournis par l'encan, photos. La prime
d'acheteur n'est pas publiée : "frais" reste null. Si la page change de
format, elle est copiée dans OUT_DIR/paquette.html ("paquette":"a_analyser").

GCSurplus (Québec seulement) et Valade (véhicules saisis, sur offre) : voir
sources_plus.py.
"""
import hashlib, io, json, os, re, sys, html, threading, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources_plus  # noqa: E402  GCSurplus et Valade
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
TZ = ZoneInfo("America/Toronto")
ATLAS = ["https://event.encanatlasauction.com", "https://bid.encanatlasauction.com", "https://cag.encanatlasauction.com"]
PAQ_SITE = "https://www.encanpaquette.com"
PAQ = PAQ_SITE + "/fr/auctions"
MAX_PHOTOS = 60  # toutes les photos de l'encan (en liens : rien à télécharger)
LIENS = False  # True : photos en liens directs vers les sites des encans
ECHEC = "echec"  # page d'un lot injoignable : on reprend la version précédente
HEAVY = {"KENWORTH", "PETERBILT", "FREIGHTLINER", "INTERNATIONAL", "MACK", "WESTERN", "STERLING", "HINO", "ISUZU", "VOLVO"}
SKIP_CF = {"vin", "mileage", "odometer", "location", "kilométrage", "kilometrage"}
LABELS = {"Motor": "Moteur", "Engine": "Moteur", "Transmission": "Transmission", "Differential_Ratio": "Différentiel",
          "Differential Ratio": "Différentiel", "Axles": "Essieux", "Wheelbase": "Empattement", "Suspension": "Suspension",
          "Color": "Couleur", "Colour": "Couleur", "Fuel": "Carburant", "Fuel Type": "Carburant", "Hours": "Heures",
          "Length": "Longueur", "GVWR": "PNBV", "Brakes": "Freins", "Tires": "Pneus", "Body": "Carrosserie",
          "Drive": "Traction", "Sleeper": "Couchette", "Year": "Année", "Make": "Marque", "Model": "Modèle"}
RAISONS = [
    (r"reprise de finance|repossess|\brepo\b|saisie?\b|huissier|remise volontaire|ex[ée]cution de jugement", "Reprise de finance ou saisie"),
    (r"faillite|bankrupt|syndic|insolvab", "Faillite"),
    (r"liquidation|going out of business|closing out|fermeture de l'entreprise|cessation des activit", "Liquidation d'entreprise"),
    (r"fin de (?:location|bail)|lease return|off[- ]lease|retour de location", "Fin de location"),
    (r"renouvellement de (?:la )?flotte|fleet (?:renewal|reduction|unit)|retir[ée]e? de la flotte|ex[- ]flotte|ex[- ]fleet", "Renouvellement de flotte"),
    (r"surplus", "Surplus"),
    (r"succession|estate sale", "Succession"),
    (r"d[ée]part [àa] la retraite|retiring|retirement sale", "Départ à la retraite"),
]
FLAGS = [
    (r"\bVGA\b|gravement accident", "VGA (gravement accidenté)", "neg"),
    (r"(?:v[ée]hicule|statut|titre|status|title)\s*[:\-]?\s*(?:\w+\s+)?(?:reconstruit|rebuilt)\b(?!\s+(?:motor|engine))|(?:reconstruit|rebuilt)\s+(?:title|status|statut)", "Statut reconstruit", "neg"),
    (r"(?:DPF|EGR|SCR|DEF)\s*(?:\w+\s+)?(?:delete|deleted|removed|retir)|filtre [àa] particules[^.]{0,30}retir|antipollution[^.]{0,30}retir|emissions? (?:delete|removed)", "Système antipollution retiré (DPF/EGR)", "neg"),
    (r"salvage|perte totale|total loss", "Perte totale / salvage", "neg"),
    (r"inond[ée]|flood", "Inondé", "neg"),
    (r"ne d[ée]marre pas|no start|non[- ]running|does(?: not|n'?t) (?:start|run)|ne roule pas|not running", "Ne démarre pas", "neg"),
    (r"pour pi[èe]ces|for parts|parts only", "Pour pièces", "neg"),
    (r"sans cl[ée]s?\b|no keys?\b", "Sans clé", "neg"),
    (r"true mileage unknown|\bTMU\b|odom[èe]tre (?:non fiable|inexact|bris)|mileage not actual", "Odomètre non fiable", "neg"),
    (r"moteur (?:bris|[àa] changer|[àa] refaire)|engine (?:issue|problem|knock|blown|needs)", "Problème moteur signalé", "neg"),
    (r"moteur reconstruit|rebuilt (?:motor|engine)|engine rebuilt|moteur refait|engine overhaul", "Moteur reconstruit (vérifiez les factures)", "info"),
    (r"factures? (?:\w+\s+)?disponibles?|invoices? available|receipts? available", "Factures disponibles", "pos"),
    (r"garantie[^.]{0,60}(?:valide|jusqu|20\d\d)|warranty[^.]{0,40}(?:valid|until|20\d\d)", "Garantie mentionnée", "pos"),
]
MOIS = {"january": "janvier", "february": "février", "march": "mars", "april": "avril", "may": "mai", "june": "juin",
        "july": "juillet", "august": "août", "september": "septembre", "october": "octobre", "november": "novembre",
        "december": "décembre"}
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
FUEL = {"gas": "Essence", "gasoline": "Essence", "diesel": "Diesel", "hybrid": "Hybride", "plug-in hybrid": "Hybride rechargeable",
        "electric": "Électrique", "flex": "Essence (flex)"}
COUL = {"black": "noir", "grey": "gris", "gray": "gris", "beige": "beige", "white": "blanc", "brown": "brun", "red": "rouge",
        "blue": "bleu", "tan": "beige", "silver": "argent"}
# Constat d'état Paquette, du plus grave au moins grave : (regex, libellé, genre)
PAQ_FLAGS = [
    (r"RANCART", "Statut SAAQ « au rancart » : vérification mécanique obligatoire avant de l'immatriculer", "neg"),
    (r"N.AVANCE PAS|NE ROULE PAS", "N'avance pas", "neg"),
    (r"REMORQUAGE", "Remorquage nécessaire", "neg"),
    (r"TRANSMISSION (?:GLISSE|BRIS|[ÀA] CHANGER)", "Transmission qui glisse", "neg"),
    (r"BRUIT (?:AU NIVEAU DU |ANORMAL|DU )?MOTEUR|MOTEUR[^;.]{0,40}BRUIT|CLAQUEMENT", "Bruit moteur signalé", "neg"),
    (r"DIFFICILE [ÀA] D[ÉE]MARRER", "Difficile à démarrer", "neg"),
    (r"ODEUR D.ESSENCE", "Odeur d'essence moteur en marche", "neg"),
    (r"INFILTRATION D.EAU", "Infiltration d'eau", "neg"),
    (r"CHENILLE (?:CRAQU|BRIS|ENDOMMAG)", "Chenille endommagée", "neg"),
    (r"EXHAUST|FUITE D.[ÉE]CHAPPEMENT", "Échappement qui fuit", "neg"),
    (r"MAL REPEINT", "Semble avoir été mal repeint", "neg"),
    (r"BATTERIE [ÀA] CHANGER|PAS DE BATTERIE", "Batterie à remplacer", "info"),
    (r"PARE-BRISE (?:FISSUR|CRAQU)", "Pare-brise fissuré", "info"),
    (r"PARE-BRISE MANQUANT", "Pare-brise manquant", "info"),
    (r"BRUIT FREIN|FREINS? TR[ÈE]S US", "Freins à vérifier", "info"),
    (r"(?:^|; )[ÀA] INSPECTER(?: ;|$)", "Mécanique non évaluée (à inspecter)", "info"),
]
TEMOINS = [(r"CHECK ENGINE|MOTEUR", "Témoin moteur allumé"), (r"AIR ?BAG|COUSSIN", "Témoin de coussin gonflable allumé"),
           (r"\bABS\b", "Témoin ABS allumé")]
FEES = [(r"doc(?:ument(?:ation)?)? fees?", "Frais de documentation"),
        (r"financial link search|lien search", "Recherche de liens financiers (RDPRM)"),
        (r"bank transfer fees?", "Virement bancaire")]


def get(url, binary=False, tries=3):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "fr-CA,fr;q=0.9,en;q=0.8"})
            with urllib.request.urlopen(req, timeout=40) as r:
                data = r.read()
                return data if binary else data.decode("utf-8", "replace")
        except Exception as e:  # noqa
            if i == tries - 1:
                print("ÉCHEC", url, e, file=sys.stderr)
                return None
            time.sleep(2 * (i + 1))


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def clean(s):
    """Texte lisible d'un bloc HTML saisi dans un éditeur (entités imbriquées, styles)."""
    s = s or ""
    for _ in range(60):
        n = html.unescape(s)
        if n == s:
            break
        s = n
    s = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", " ", s)
    s = re.sub(r"<[^>]*>", " ", s)
    s = re.sub(r"<[^>]*$", " ", s)  # balise coupée en fin de bloc
    s = re.sub(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]", "", s)  # caractères invisibles
    s = re.sub(r"\s+", " ", s).strip()
    return s


def cf(page, label):
    """Valeur d'un champ « detail__cf » (VIN, Mileage...)."""
    m = re.search(r'detail__cfName">\s*' + label + r'\s*</div>\s*<div class="detail__cfValue">(.*?)</div>', page, re.S | re.I)
    return text(m.group(1)) if m else ""


def iso(us):
    for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M"):
        try:
            return datetime.strptime(us.strip(), fmt).replace(tzinfo=TZ).isoformat()
        except Exception:
            pass
    return ""


def category(title):
    t = title.upper()
    if re.search(r"TRAILER|REMORQUE|SEMI-TRAILER|FLATBED TRAILER", t):
        return "Remorque"
    if re.search(r"\bRV\b|MOTORHOME|MOTORISÉ|ROULOTTE|CAMPER|FIFTH WHEEL|TRAVEL TRAILER", t):
        return "VR"
    if re.search(r"E-?450|E-?350|TRANSIT|SPRINT|PROMASTER|SAVANA|EXPRESS|\bBOX\b|CUBE|NPR|NRR", t):
        return "Utilitaire"
    w = t.split()
    if len(w) > 1 and w[1] in HEAVY:
        return "Camion lourd"
    return "Auto / camionnette"


def place(raw):
    """« Lanoraie,Quebec,Canada » -> « Lanoraie, Québec »."""
    parts = [p.strip() for p in (raw or "").split(",") if p.strip()]
    parts = [{"quebec": "Québec", "qc": "Québec", "ontario": "Ontario", "on": "Ontario"}.get(p.lower(), p) for p in parts]
    return ", ".join(p for p in parts if p.lower() != "canada")


def terms(page):
    """Conditions de l'encan lues dans la fenêtre « Terms & Conditions » d'une page de lot Atlas."""
    m = re.search(r'id="TermsAndConditions"(.*?)(?:id="ShippingInformation"|class="modal fade")', page, re.S)
    t = clean(m.group(1)) if m else ""
    t = re.sub(r'^"?>\s*', "", t)
    t = re.sub(r"\s*Close\s*$", "", t)
    m = re.search(r'id="ShippingInformation"(.*?)(?:Close\s*</button>|class="modal fade"|This Auction Uses)', page, re.S)
    ship = clean(m.group(1)) if m else ""
    ship = re.sub(r'^"?>\s*', "", ship)
    ship = re.sub(r"\s*Close\s*$", "", ship)
    if not t:
        return None
    out = {"texte": t[:6000], "livraison": ship[:1500]}
    tiers = []
    for lo, hi, p in re.findall(r"\$?(\d[\d,]*)\s*to\s*\$?(\d[\d,]*)\s*:\s*(\d+(?:\.\d+)?)\s*%", t):
        tiers.append([float(lo.replace(",", "")), float(p) / 100])
    for lo, p in re.findall(r"\$?(\d[\d,]*)\s*and over\s*:\s*(\d+(?:\.\d+)?)\s*%", t):
        tiers.append([float(lo.replace(",", "")), float(p) / 100])
    tiers.sort()
    if tiers:
        out["prime"] = [[lo, (tiers[i + 1][0] - 0.01) if i + 1 < len(tiers) else 1e12, p] for i, (lo, p) in enumerate(tiers)]
    fixes = []
    for amt, what in re.findall(r"(\d[\d ]*[,.]\d{2})\s*\$\s*([A-Za-z ]{3,40})", t):
        for rx, lab in FEES:
            if re.match(rx, what.strip(), re.I):
                v = float(amt.replace(" ", "").replace(",", "."))
                if lab == "Virement bancaire":
                    out["virement"] = v
                elif lab not in [f[0] for f in fixes]:
                    fixes.append([lab, v])
    out["fixes"] = fixes
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%\s*fee applies to any amount paid by credit card", t, re.I)
    if m:
        out["carte"] = float(m.group(1).replace(",", "."))
    m = re.search(r"credit card,? with a maximum of \$?(\d[\d,]*)", t, re.I)
    if m:
        out["carteMax"] = float(m.group(1).replace(",", ""))
    out["misesVendeur"] = bool(re.search(r"permits bids to be placed by the auctioneer|seller or an agent on the seller", t, re.I))
    out["voitMax"] = bool(re.search(r"see all bids placed including any maximum", t, re.I))
    out["telQuel"] = bool(re.search(r"AS IS,? WHERE IS|sans garantie|tels? quels?", t, re.I))
    return out


def raison_flags(txt):
    raison = next((lab for rx, lab in RAISONS if re.search(rx, txt, re.I)), "")
    flags = []
    for rx, lab, kind in FLAGS:
        if re.search(rx, txt, re.I) and lab not in [f[0] for f in flags]:
            flags.append([lab, kind])
    m = re.search(r"(?:SAAQ|PEP|mechanical|m[ée]canique)[^.]{0,30}?(?:inspection)?[^.]{0,20}?(?:valid|valide)\w*\s+(?:until|jusqu'?(?:au|en|à)?)\s+([A-Za-zéû]+)\s+(\d{4})", txt, re.I)
    if m:
        mois = MOIS.get(m.group(1).lower(), m.group(1).lower())
        flags.append([f"Inspection mécanique valide jusqu'en {mois} {m.group(2)}", "pos"])
    return raison, flags


def resize(data):
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        im.thumbnail((800, 600))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=66, optimize=True, progressive=True)
        return b.getvalue()
    except Exception:
        return data


def vignettes(out, lots):
    """Vignette 640 x 480 de la 1re photo de chaque lot (champ « vignette »)."""
    try:
        from PIL import Image, ImageOps
    except Exception:
        print("Pillow absent : pas de vignettes", file=sys.stderr)
        for l in lots:
            l.pop("vignette", None)
        return
    d = os.path.join(out, "vignettes")
    os.makedirs(d, exist_ok=True)
    keep, faites = set(), 0
    for l in lots:
        l.pop("vignette", None)
        u = next((p for p in l.get("photos") or [] if p.startswith("https://")), "")
        if not u:
            continue
        name = f"{l['id']}-{hashlib.sha1(u.encode()).hexdigest()[:10]}.jpg"
        path = os.path.join(d, name)
        if not os.path.exists(path):
            data = get(u, binary=True)
            if not data:
                continue
            try:
                im = Image.open(io.BytesIO(data))
                im.draft("RGB", (1280, 960))  # décodage JPEG réduit : plus rapide
                im = ImageOps.exif_transpose(im).convert("RGB")  # photo prise de côté : on la redresse
                im.thumbnail((640, 480))
                im.save(path, "JPEG", quality=70, optimize=True, progressive=True)
                faites += 1
            except Exception as e:  # noqa
                print("VIGNETTE", l["id"], e, file=sys.stderr)
                continue
            time.sleep(0.2)
        keep.add(name)
        l["vignette"] = f"vignettes/{name}"
    for f in os.listdir(d):
        if f not in keep:
            os.remove(os.path.join(d, f))
    print(f"vignettes : {len(keep)} ({faites} nouvelles)")


VUE_MAX = (1600, 1200)   # taille des photos de la visionneuse : nette sur un téléphone ou un écran d'ordi
VUE_BUDGET_S = 9 * 60    # au-delà, les photos restantes seront faites à la prochaine mise à jour


def vues(out, lots):
    """Copie légère (1600 x 1200, ~200 Ko) de chaque photo, pour la visionneuse (champ « vues »).

    Les photos originales de Paquette font environ 5 Mo (5712 x 4284) : sans copie, chaque photo
    prend 1 à 2 secondes à s'afficher. vues[i] correspond à photos[i] ; "" = pas encore faite
    (la page affiche alors l'originale). Les copies déjà faites sont gardées, les autres effacées.
    """
    try:
        from PIL import Image, ImageOps
    except Exception:
        for l in lots:
            l.pop("vues", None)
        return
    from concurrent.futures import ThreadPoolExecutor
    d = os.path.join(out, "vues")
    os.makedirs(d, exist_ok=True)
    debut = time.monotonic()

    def nom(u):
        return hashlib.sha1(u.encode()).hexdigest()[:16] + ".jpg"

    verrous = {}

    def verrou(u):  # au plus 3 téléchargements à la fois par site (6 pour le stockage Amazon)
        h = urllib.parse.urlsplit(u).hostname or ""
        if h not in verrous:
            verrous[h] = threading.Semaphore(6 if h.endswith("amazonaws.com") else 3)
        return verrous[h]

    def faire(u):
        path = os.path.join(d, nom(u))
        if os.path.exists(path):
            return True
        if time.monotonic() - debut > VUE_BUDGET_S:
            return False
        with verrou(u):
            data = get(u, binary=True, tries=2)
        if not data:
            return False
        try:
            im = Image.open(io.BytesIO(data))
            im.draft("RGB", VUE_MAX)  # décodage JPEG réduit : beaucoup plus rapide
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail(VUE_MAX)
            tmp = path + ".tmp"
            im.save(tmp, "JPEG", quality=74, optimize=True, progressive=True)
            os.replace(tmp, path)
            return True
        except Exception as e:  # noqa
            print("VUE", u, e, file=sys.stderr)
            return False

    urls = []
    for l in lots:
        for u in l.get("photos") or []:
            if u.startswith("https://") and u not in urls:
                urls.append(u)
    # les premières photos de chaque lot d'abord : ce sont celles qu'on voit en premier
    urls.sort(key=lambda u: min((l.get("photos") or []).index(u) for l in lots if u in (l.get("photos") or [])))
    for u in urls:
        verrou(u)  # créés avant les fils pour éviter une course
    with ThreadPoolExecutor(max_workers=8) as ex:
        ok = dict(zip(urls, ex.map(faire, urls)))
    keep = set()
    for l in lots:
        v = [nom(u) if ok.get(u) else "" for u in l.get("photos") or []]
        keep.update(x for x in v if x)
        if any(v):
            l["vues"] = [f"vues/{x}" if x else "" for x in v]
        else:
            l.pop("vues", None)
    for f in os.listdir(d):
        if f not in keep:
            os.remove(os.path.join(d, f))
    manque = sum(1 for u in urls if not ok.get(u))
    print(f"vues : {len(keep)} photos légères" + (f", {manque} à faire la prochaine fois" if manque else ""))


def save_photo(out, lot_id, n, url):
    rel = f"photos/{lot_id}-{n}.jpg"
    data = get(url, binary=True)
    if not data:
        return None
    os.makedirs(os.path.join(out, "photos"), exist_ok=True)
    with open(os.path.join(out, rel), "wb") as f:
        f.write(resize(data))
    return rel


def house(base):
    return "CAG (via Atlas)" if "cag." in base else ("Atlas : appel d'offres" if "bid." in base else "Encan Atlas")


def atlas_events(base):
    """(encans, site_joignable)"""
    evs, ok = {}, False
    host = base.split("//")[1].split(".")[0]
    for flt in ("Current", "Preview"):
        page = get(f"{base}/?ViewFilter={flt}")
        if page is None:
            continue
        ok = True
        for eid, slug in re.findall(r'/Event/Details/(\d+)/([^"\'#?]+)', page):
            evs.setdefault(eid, {"id": f"{host}-{eid}", "url": f"{base}/Event/Details/{eid}/{slug}", "flt": flt})
    return list(evs.values()), ok


def atlas_lot_ids(ev):
    ids = []
    for p in range(0, 20):
        page = get(f"{ev['url']}?page={p}&PageSize=100&ViewStyle=list")
        if page is None:
            ev["echec"] = True
            break
        if p == 0:
            m = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
            ev["nom"] = text(m.group(1)) if m else ""
            m = re.search(r"First Lot Closes\s*</strong>\s*([^<]+)", page)
            ev["fin"] = iso(m.group(1)) if m else ""
            m = re.search(r"Starts\s*</strong>\s*([^<]+)", page)
            ev["debut"] = iso(m.group(1)) if m else ""
        found = []
        for lid, slug, lotno in re.findall(r'/Event/LotDetails/(\d+)/([^"\'#?]+)"[^>]*>\s*Lot\s+([\w-]+)', page):
            if lid not in [i[0] for i in ids] and lid not in [f[0] for f in found]:
                found.append((lid, slug, lotno))
        if not found:
            # liste sans numéros de lot visibles
            for lid, slug in re.findall(r'/Event/LotDetails/(\d+)/([^"\'#?]+)', page):
                if lid not in [i[0] for i in ids] and lid not in [f[0] for f in found]:
                    found.append((lid, slug, ""))
        if not found:
            break
        ids += found
    return ids


def atlas_lot(base, ev, lid, slug, lotno, out, existing):
    url = f"{base}/Event/LotDetails/{lid}/{slug}"
    page = get(url)
    if not page:
        return ECHEC
    if "conditions" not in ev:
        ev["conditions"] = terms(page)
    m = re.search(r'<meta property="og:title" content="([^"]+)"', page)
    title = html.unescape(m.group(1)).strip() if m else slug.replace("-", " ")
    vin = re.sub(r"[^A-HJ-NPR-Z0-9]", "", cf(page, "VIN").upper())
    if not re.match(r"^(19[5-9]\d|20[0-3]\d)\b", title) and len(vin) != 17:
        return None  # pas un véhicule (conteneur, équipement...)
    if re.search(r"Bidding has ended on this item|awe-rt-ShowOnEnd[^>]*style=\"display:\s*block", page) and "data-action-time" not in page:
        return None
    price = re.search(r'awe-rt-CurrentPrice[^>]*>\s*\$<span class="NumberPart">([\d,\.]+)', page)
    bids = re.search(r'awe-rt-AcceptedListingActionCount[^>]*>(\d+)', page)
    end = re.search(r'data-action-time="([^"]+)"', page)
    reserve = re.search(r'<span class="[^"]*awe-rt-ReserveStatus[^"]*">\s*<span[^>]*>([^<]*)</span>', page)
    km = cf(page, "Mileage") or cf(page, "Odometer") or cf(page, "Kilom[ée]trage")
    kmn = re.search(r"([\d,\. ]+)\s*km", km, re.I)
    details = []
    for n, v in re.findall(r'detail__cfName">\s*(.*?)\s*</div>\s*<div class="detail__cfValue">(.*?)</div>', page, re.S):
        n, v = text(n), text(v)
        if v and n.lower() not in SKIP_CF and len(details) < 14:
            details.append([LABELS.get(n, n.replace("_", " ")), v[:120]])
    m = re.search(r'detail__sectionBody description">(.*?)(?:<div class="detail__section"|detail__sectionHeading|detail__cfName)', page, re.S)
    desc = clean(m.group(1)) if m else ""
    desc = re.sub(r"\*{3}.*?\*{3}", " ", desc)
    desc = re.sub(r"\s+", " ", desc).strip()[:1500]
    raison, flags = raison_flags(title + " . " + desc)
    m = re.match(r"\s*Fran[çc]ais\s*:?\s*(.+?)\s*(?:Anglais|English)\s*:?\s", desc + " ", re.S)
    if m and len(m.group(1)) > 15:
        desc = m.group(1).strip()  # garder la version française
    loc = cf(page, "Location")
    w = title.split()
    year = int(w[0]) if w and w[0].isdigit() else None
    make = " ".join(w[1:3]) if len(w) > 2 and w[1].upper() == "WESTERN" else (w[1] if len(w) > 1 else "")
    model = title[len(w[0]) + 1 + len(make):].strip() if year else title
    lot_id = f"atlas-{lid}"
    imgs = []
    for p in re.findall(r'listingImages/(\d+/[0-9a-f-]+)_largesize\.jpg', page):
        if p not in imgs:
            imgs.append(p)
    photos = []
    for n, p in enumerate(imgs[:MAX_PHOTOS], 1):
        rel = f"photos/{lot_id}-{n}.jpg"
        if LIENS:
            photos.append(f"{base}/Content/listingImages/{p}_largesize.jpg")
        elif rel in existing or save_photo(out, lot_id, n, f"{base}/Content/listingImages/{p}_largesize.jpg"):
            photos.append(rel)
    cag = "cag." in base
    return {
        "id": lot_id, "encan": house(base), "evId": ev["id"], "evenement": ev.get("nom", ""), "lot": lotno, "titre": title,
        "annee": year, "marque": make.title(), "modele": model, "type": category(title),
        "vin": vin if len(vin) == 17 else "", "km": int(re.sub(r"[^\d]", "", kmn.group(1))) if kmn else None,
        "prix": float(price.group(1).replace(",", "")) if price else None, "mises": int(bids.group(1)) if bids else None,
        "reserve": text(reserve.group(1)) if reserve else "", "finISO": iso(end.group(1)) if end else ev.get("fin", ""),
        "lieu": place(loc) or ("Montréal" if cag else ""), "lieuCarte": loc or ("3675 boulevard Saint-Jean-Baptiste, Montréal, QC H1B 4B2" if cag else ""),
        "details": details, "description": desc, "raison": raison, "drapeaux": flags,
        "url": url, "fmode": "pct" if cag else "atlas", "frais": 10 if cag else None, "photos": photos,
        "photosSource": [f"{base}/Content/listingImages/{p}_largesize.jpg" for p in imgs[:MAX_PHOTOS]],
    }


def attrs(tag):
    return {k: html.unescape(v) for k, v in re.findall(r'(data-[\w-]+)="([^"]*)"', tag)}


def when_fr(iso_s):
    """« 2026-12-14T14:00:00-05:00 » -> « lundi 14 décembre, 14 h »."""
    d = datetime.fromisoformat(iso_s).astimezone(TZ)
    return f"{JOURS[d.weekday()]} {d.day} {MOIS_FR[d.month - 1]}, {d.hour} h" + (f" {d.minute:02d}" if d.minute else "")


def money_fr(v):
    return f"{v:,.0f}".replace(",", " ") + " $"


def city_case(s):
    return " ".join("-".join(p[:1].upper() + p[1:].lower() for p in w.split("-")) for w in s.split())


def sentence(s):
    """« PNEUS AVANT USÉS » -> « Pneus avant usés » (les sigles restent en majuscules)."""
    s = s.strip(" *").strip()
    if s.upper() == s and re.search(r"[A-ZÀ-Ü]{4}", s):
        s = s.lower()
        for ac in ("saaq", "oem", "tpms", "abs", "awd", "niv", "vin", "dpf", "egr", "ev"):
            s = re.sub(rf"\b{ac}\b", ac.upper(), s)
    return s[:1].upper() + s[1:]


def paq_category(make, model, title):
    mk, md = make.upper(), model.upper()
    if mk in ("SKI-DOO", "LYNX") or re.search(r"MOTONEIGE|SNOWMOBILE", md):
        return "Motoneige"
    if (mk == "CAN-AM" and re.search(r"RYKER|SPYDER", md)) or mk in ("HARLEY-DAVIDSON", "DUCATI", "TRIUMPH", "KTM", "INDIAN"):
        return "Moto / 3 roues"
    if mk == "CAN-AM" or re.search(r"\b(?:VTT|ATV|UTV)\b", md):
        return "VTT / côte à côte"
    if mk in ("JAYCO", "FOREST RIVER", "KEYSTONE", "COACHMEN", "HEARTLAND", "GRAND DESIGN", "DUTCHMEN", "STARCRAFT", "WINNEBAGO",
              "THOR", "ROCKWOOD", "PRIME TIME", "PROWLER") or re.search(r"ROULOTTE|JAYFLIGHT|FIFTH WHEEL|TRAVEL TRAILER", md):
        return "VR"
    return category(title)


def paq_sections(page):
    """Constat d'état : [(titre, [éléments])], sans la galerie de photos."""
    out = []
    for chunk in page.split('<div class="damage-section">')[1:]:
        m = re.search(r'damage-section__title">(.*?)</h4>\s*(?:<ul class="damage-list">(.*?)</ul>|<p[^>]*>(.*?)</p>|<div class="damage-gallery)', chunk, re.S)
        if not m:
            continue
        if m.group(2) is not None:
            items = [text(x) for x in re.findall(r"<li>(.*?)</li>", m.group(2), re.S)]
        elif m.group(3) is not None:
            items = [text(x) for x in re.split(r"<br\s*/?>", m.group(3))]
        else:
            continue
        items = [i for i in items if i]
        if items:
            out.append((text(m.group(1)), items))
    return out


def paq_lot(card, voie, stop, out, existing):
    iid = card["data-item-id"]
    url = f"{PAQ_SITE}/fr/auctions/details/{iid}"
    page = get(url)
    if not page:
        return ECHEC
    sp = {}
    for a, b in re.findall(r'spec-item__label">(.*?)</span>\s*<span class="spec-item__value">(.*?)</span>', page, re.S):
        sp.setdefault(text(a), text(b))
    year = int(sp["Année"]) if sp.get("Année", "").isdigit() else None
    make, model, trim = sp.get("Marque", ""), sp.get("Modèle", ""), sp.get("Finition", "")
    if model and model == model.lower():
        model = model.upper()
    title = " ".join(x for x in [str(year or ""), make.upper(), model.upper(), trim.upper()] if x)
    vin = re.sub(r"[^A-HJ-NPR-Z0-9]", "", sp.get("NIV", "").upper())
    details = []
    km = None
    m = re.match(r"([\d,\. ]+)\s*(km|kilom|mi)", sp.get("Odomètre", ""), re.I)
    if m:
        n = int(re.sub(r"[^\d]", "", m.group(1)) or 0)
        if n and m.group(2).lower().startswith("mi"):
            km = round(n * 1.609344)
            details.append(["Odomètre affiché", f"{n:,} milles".replace(",", " ")])
        elif n:
            km = n
    mot = sp.get("Moteur", "")
    mot = re.sub(r"^(\d+)\s*CC$", r"\1 cc", mot, flags=re.I)
    if sp.get("Cylindrée (L)"):
        mot = f"{mot} ({sp['Cylindrée (L)']})" if mot else sp["Cylindrée (L)"]
    ext, intr = sp.get("Couleur extérieure", ""), sp.get("Couleur intérieure", "")
    intr = COUL.get(intr.lower(), intr.lower())
    pav, par = sp.get("Pneus avant", ""), sp.get("Pneus arrière", "")
    tread = lambda s: int(re.match(r"\s*(\d+)\s*/\s*32", s).group(1)) if re.match(r"\s*(\d+)\s*/\s*32", s) else None
    tv, tr = tread(pav), tread(par)
    tire = lambda s, t: f"{t}/32 po" if t is not None else s
    equip = [text(x) for x in re.findall(r'equipment-item">\s*<i[^>]*></i>\s*<span>(.*?)</span>', page, re.S)]
    start = re.search(r'Mise de départ</span>\s*<span class="auction-info__value">\s*\$?([\d,\.]+)', page)
    inc = re.search(r'Incrément</span>\s*<span class="auction-info__value">\s*\$?([\d,\.]+)', page)
    start = float(start.group(1).replace(",", "")) if start else None
    inc = float(inc.group(1).replace(",", "")) if inc else None
    stock = re.search(r'auction-details-hero__stock">\s*([^<]+)<', page)
    eq_txt = ""
    for e in equip:
        if len(eq_txt) + len(e) > 220:
            eq_txt += "…"
            break
        eq_txt += (", " if eq_txt else "") + e
    for lab, val in (["Moteur", mot], ["Carburant", FUEL.get(sp.get("Carburant", "").lower(), sp.get("Carburant", ""))],
                     ["Transmission", sp.get("Transmission", "")], ["Traction", sp.get("Rouage d'entraînement", "")],
                     ["Portes", sp.get("Portes", "")], ["Couleur", ext + (f", intérieur {intr}" if intr else "")],
                     ["Roues", sentence(sp.get("Type de roues", ""))],
                     ["Pneus", f"avant {tire(pav, tv)}, arrière {tire(par, tr)}" if pav or par else ""],
                     ["Équipements", eq_txt],
                     ["Mise de départ", (money_fr(start) + (f", paliers de {money_fr(inc)}" if inc else "")) if start else ""],
                     ["Voie", f"{voie['nom']} ({voie['couleur']}), " + ("1re : sur le block" if voie["block"] else f"{voie['pos']}e dans la file")],
                     ["No de stock", stock.group(1).strip().lstrip("#") if stock else ""]):
        if val:
            details.append([lab, val])
    secs = paq_sections(page)
    desc, upper_all, temoins, meca = [], [], [], []
    for title_s, items in secs:
        upper_all += [i.upper() for i in items]
        if title_s.lower().startswith("témoins"):
            temoins = [i for i in items if i.upper() != "AUCUN"]
            desc.append("Témoins au tableau de bord : " + (", ".join(temoins) if temoins else "aucun") + ".")
            continue
        if title_s.lower().startswith("problèmes méca"):
            meca = items
        keep = [sentence(i) for i in items if not re.match(r"^\(?\s*VOIR LES PHOTOS", i, re.I)]
        if keep:
            desc.append(f"{title_s} : " + "; ".join(keep) + ".")
    desc.append("Vendu tel quel, sans garantie.")
    blob = " ; ".join(upper_all)
    flags, fixes = [], []
    for rx, lab, kind in PAQ_FLAGS:
        if kind == "neg" and re.search(rx, blob):
            flags.append([lab, "neg"])
    for t in temoins:
        for rx, lab in TEMOINS:
            if re.search(rx, t.upper()) and lab not in [f[0] for f in flags]:
                flags.append([lab, "neg"])
    for amt, tax, what in re.findall(r"FRAIS (?:DE|D')\s*(\d[\d\s]*(?:[,.]\d{2})?)\s*\$\s*(PLUS TAXES|\+\s*TAXES)?\s*POUR\s+(?:LA |LE |LES |L')?([A-ZÀ-Ü' -]{2,30}?)\s*(?:\*|;|\.|$)", blob):
        v = float(re.sub(r"\s", "", amt).replace(",", "."))
        what = what.strip().lower()
        lab = "Clé" if what.startswith("cl") else what.capitalize()
        fixes.append([f"{lab} (frais annoncés sur le lot)", v])
        flags.append([f"{lab} : {v:,.0f} $ + taxes en plus".replace(",", " "), "neg"])
    tmin = min([t for t in (tv, tr) if t is not None], default=None)
    if tmin is not None and tmin <= 2:
        flags.append([f"Pneus finis ({tmin}/32 po)", "neg"])
    elif tmin is not None and tmin <= 4:
        flags.append([f"Pneus usés ({tmin}/32 po)", "info"])
    for rx, lab, kind in PAQ_FLAGS:
        if kind != "neg" and re.search(rx, blob):
            flags.append([lab, kind])
    _, gen = raison_flags(" ; ".join(desc))
    for f in gen:
        if f[0] not in [x[0] for x in flags] and not (f[0] == "Ne démarre pas" and any(x[0] == "N'avance pas" for x in flags)):
            flags.append(f)
    if meca and re.search(r"PAS AU MOMENT DE L.INSPECTION|^AUCUN", meca[0].upper()):
        flags.append(["Aucun problème mécanique noté à l'inspection", "pos"])
    if any(t.lower().startswith("témoins") and [i.upper() for i in items] == ["AUCUN"] for t, items in secs):
        flags.append(["Aucun témoin allumé", "pos"])
    name = re.search(r'lot-dealer__name">(.*?)</span>', page, re.S)
    addr = re.search(r'lot-dealer__address">(.*?)</address>', page, re.S)
    name = text(name.group(1)) if name else ""
    addr = text(addr.group(1)) if addr else ""
    parts = [p.strip() for p in addr.split(",") if p.strip()]
    city = city_case(parts[-1]) if parts else ""
    addr_n = ", ".join(parts[:-1] + [city]) if parts else ""
    cfx = re.search(r'href="(https://vhr\.carfax\.ca/[^"]+)"', page)
    sheet = re.search(r'href="(https://www\.encanpaquette\.com/vehicle-sheet/\d+)"', page)
    cur = re.search(r'data-current-bid="(\d+)"', page) or re.search(r"(\d+)", card.get("data-current-bid", "") or "x")
    cnt = re.search(r"data-bid-count>\s*(\d+)\s*<", page)
    mises = int(cnt.group(1)) if cnt else None
    cents = int(cur.group(1)) if cur else 0
    prix = cents / 100 if cents > 0 and (mises is None or mises > 0) else None
    nxt = re.search(r"(\d+)", card.get("data-minimum-bid", "") or "x")
    own = card.get("data-stop-date", "")
    fin = own or stop
    lot_id = f"paquette-{iid}"
    imgs = [u for u in dict.fromkeys(re.findall(r'data-image="([^"]+)"', page)) if u.startswith("https://")]
    photos = []
    for n, u in enumerate(imgs[:MAX_PHOTOS], 1):
        rel = f"photos/{lot_id}-{n}.jpg"
        if LIENS:
            photos.append(u)
        elif rel in existing or save_photo(out, lot_id, n, u):
            photos.append(rel)
    mk = make.title() if len(make) > 3 else make.upper()
    return {
        "id": lot_id, "encan": "Encan Paquette", "evId": f"paquette-{card.get('data-auction-id', '')}", "evenement": "Encan simultané",
        "lot": "", "voie": voie, "ordre": voie["pos"] * 10 + voie["n"], "titre": title, "annee": year, "marque": mk,
        "modele": " ".join(x for x in (model, trim) if x), "type": paq_category(make, model, title),
        "vin": vin if len(vin) == 17 else "", "km": km, "prix": prix, "mises": mises, "reserve": "",
        "miseDepart": start, "increment": inc, "miseMin": int(nxt.group(1)) / 100 if nxt else None,
        "finISO": datetime.fromisoformat(fin).astimezone(TZ).isoformat() if fin else "", "finApres": not own,
        "lieu": f"{city} ({name})" if city and name else city or name, "adresse": f"{name} : {addr_n}" if name and addr_n else addr_n,
        "lieuCarte": f"{addr_n}, QC" if addr_n else "", "details": details, "description": " ".join(desc)[:1800],
        "raison": "", "drapeaux": flags[:10], "fixes": fixes, "url": url, "fmode": "pct", "frais": None,
        "carfax": cfx.group(1) if cfx else "", "ficheVehicule": sheet.group(1) if sheet else "",
        "photos": photos, "photosSource": imgs[:MAX_PHOTOS],
    }


def paquette(out, existing, prev_lots=None):
    page = get(PAQ) or ""
    if not page:
        return {"etat": "erreur", "statut": "Site injoignable"}, [], page
    if "auction-empty-state" in page:
        m = re.search(r'auction-empty-state__next[^>]*>(.*?)</', page, re.S)
        nxt = text(m.group(1)) if m else ""
        return {"etat": "vide", "statut": "Aucune enchère en cours", "detail": nxt or "Vente habituelle le lundi; liste envoyée le vendredi"}, [], page
    cards = [attrs(m.group(0)) for m in re.finditer(r'<article\s[^>]*class="auction-card[^"]*"[^>]*>', page)]
    cards = [c for c in cards if c.get("data-item-id", "").isdigit()]
    if not cards:
        return {"etat": "a_analyser", "statut": "Enchères en ligne", "detail": "Lots à importer"}, [], page
    lanes = {}
    for c in cards:
        lanes.setdefault(c.get("data-lane", "0"), []).append(c)
    lots = []
    for ln, cs in sorted(lanes.items()):
        cs.sort(key=lambda c: int(c.get("data-sort-order") or 0))
        stop = next((c["data-stop-date"] for c in cs if c.get("data-stop-date")), "")
        for pos, c in enumerate(cs, 1):
            lab = c.get("data-wait-label", "")
            col = re.search(r"\(([^)]+)\)", lab)
            n = int(ln) + 1 if ln.isdigit() else 1
            voie = {"n": n, "nom": c.get("data-lane-name") or f"Voie {n}", "couleur": col.group(1).lower() if col else "",
                    "pos": pos, "block": c.get("data-is-block") == "true"}
            lot = paq_lot(c, voie, stop, out, existing)
            if lot == ECHEC:
                old = (prev_lots or {}).get(f"paquette-{c['data-item-id']}")
                lot = dict(reuse(old), voie=voie, ordre=voie["pos"] * 10 + voie["n"]) if old else None
            if lot:
                lots.append(lot)
            time.sleep(0.3)
    if not lots:
        return {"etat": "a_analyser", "statut": "Enchères en ligne", "detail": "Lots à importer"}, [], page
    first = min((l["finISO"] for l in lots if l["finISO"]), default="")
    aid = cards[0].get("data-auction-id", "")
    nl = len(lanes)
    fmt = "Encan simultané" + (f" en {nl} voies" if nl > 1 else "")
    detail = (f"{when_fr(first)[:1].upper() + when_fr(first)[1:]} (premiers lots)" if first else "Date à confirmer") + f" · {fmt} · {len(lots)} véhicules"
    return {"etat": "ok", "id": f"paquette-{aid}", "statut": fmt, "detail": detail, "finISO": first, "voies": nl}, lots, page


def load_prev(path):
    """lots.json de la mise à jour précédente (ou un catalogue vide)."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("lots"), list):
            d.setdefault("evenements", [])
            return d
    except Exception:
        pass
    return {"lots": [], "evenements": []}


def still_open(l, now, grace_h=0):
    fin = (l or {}).get("finISO") or ""
    if not fin:
        return True
    try:
        return datetime.fromisoformat(fin) > now - timedelta(hours=grace_h)
    except Exception:
        return False


def reuse(l):
    """Lot repris tel quel de la mise à jour précédente."""
    l = dict(l)
    if LIENS and l.get("photosSource"):
        l["photos"] = list(l["photosSource"])
    return l


def stale(prev_maj):
    try:
        return "Site injoignable à la dernière vérification : données du " + when_fr(prev_maj)
    except Exception:
        return "Site injoignable à la dernière vérification"


def main():
    global LIENS
    args = [a for a in sys.argv[1:] if a != "--liens"]
    LIENS = len(args) < len(sys.argv) - 1
    if args and args[0] == "photo":
        _, out, lot_id, n, url = args
        print(save_photo(out, lot_id, int(n), url) or "ÉCHEC")
        return
    out = args[0] if args else "out"
    existing = set()
    if len(args) > 1 and os.path.exists(args[1]):
        existing = {l.strip() for l in open(args[1]) if l.strip()}
    os.makedirs(out, exist_ok=True)
    prev = load_prev(os.path.join(out, "lots.json"))
    prev_lots = {l.get("id"): l for l in prev["lots"] if isinstance(l, dict)}
    prev_evs = [e for e in prev["evenements"] if isinstance(e, dict)]
    now = datetime.now(TZ)
    lots, events, pannes = [], [], []
    for base in ATLAS:
        name = house(base)
        evs, ok = atlas_events(base)
        if not ok:
            old = [reuse(l) for l in prev["lots"] if isinstance(l, dict) and l.get("encan") == name and still_open(l, now)]
            lots += old
            olds = [dict(e, detail=stale(prev.get("maj", ""))) for e in prev_evs if e.get("maison") == name]
            events += olds or [{"maison": name, "nom": "Site injoignable", "detail": stale(prev.get("maj", "")),
                                "url": "https://encanatlasauction.com/", "actif": False}]
            pannes.append(f"{name} injoignable ({len(old)} lots repris)")
            continue
        for ev in evs:
            ids = atlas_lot_ids(ev)
            if ev.get("echec"):
                old = [reuse(l) for l in prev["lots"] if isinstance(l, dict) and l.get("evId") == ev["id"] and still_open(l, now)]
                lots += old
                pe = next((e for e in prev_evs if e.get("id") == ev["id"]), None)
                if pe:
                    events.append(dict(pe, detail=stale(prev.get("maj", ""))))
                pannes.append(f"{ev['id']} injoignable ({len(old)} lots repris)")
                continue
            if ev.get("fin"):
                try:
                    if datetime.fromisoformat(ev["fin"]) < now and ev["flt"] != "Current":
                        continue
                except Exception:
                    pass
            n_before = len(lots)
            for lid, slug, lotno in ids:
                lot = atlas_lot(base, ev, lid, slug, lotno, out, existing)
                if lot == ECHEC:
                    old = prev_lots.get(f"atlas-{lid}")
                    lot = reuse(old) if old else None
                    pannes.append(f"lot atlas-{lid} injoignable" + (" (repris)" if old else ""))
                if lot and still_open(lot, now):
                    lots.append(lot)
                time.sleep(0.3)
            if len(lots) > n_before or ev["flt"] == "Preview":
                events.append({"id": ev["id"], "maison": name, "nom": ev.get("nom", ""), "url": ev["url"],
                               "finISO": ev.get("fin", ""), "debutISO": ev.get("debut", ""), "actif": ev["flt"] == "Current",
                               "lots": len(ids), "vehicules": len(lots) - n_before, "conditions": ev.get("conditions")})
    paq, paq_lots, paq_html = paquette(out, existing, prev_lots)
    if paq["etat"] in ("erreur", "a_analyser") and not paq_lots:
        old = [reuse(l) for l in prev["lots"] if isinstance(l, dict) and l.get("encan") == "Encan Paquette" and still_open(l, now, 8)]
        if old:
            pe = next((e for e in prev_evs if e.get("maison") == "Encan Paquette"), {})
            paq = dict(paq, id=pe.get("id", ""), statut=pe.get("nom") or paq["statut"], finISO=pe.get("finISO", ""),
                       detail=stale(prev.get("maj", "")) + (" · " + pe["detail"] if pe.get("detail") else ""))
            paq_lots = old
            pannes.append(f"Encan Paquette : {paq['etat']} ({len(old)} lots repris)")
    lots += paq_lots
    events.append({"id": paq.get("id", ""), "maison": "Encan Paquette", "nom": paq["statut"], "detail": paq.get("detail", ""), "url": PAQ,
                   "finISO": paq.get("finISO", ""), "actif": paq["etat"] in ("ok", "a_analyser") or bool(paq_lots),
                   "lots": len(paq_lots) or None, "vehicules": len(paq_lots) or None})
    for fn in (sources_plus.gcsurplus, sources_plus.valade, sources_plus.maison_encans):
        try:
            ev, new, ok = fn(get, TZ, category, raison_flags, MAX_PHOTOS)
        except Exception as e:  # format du site changé : on garde la version précédente
            print("ERREUR", fn.__name__, e, file=sys.stderr)
            ev, new, ok = None, [], False
        if not ok:
            name = {"gcsurplus": "GCSurplus", "valade": "Valade (véhicules saisis)", "maison_encans": "La Maison des Encans"}[fn.__name__]
            new = [reuse(l) for l in prev["lots"] if isinstance(l, dict) and l.get("encan") == name and still_open(l, now)]
            pe = next((e for e in prev_evs if e.get("maison") == name), None)
            ev = dict(pe, detail=stale(prev.get("maj", ""))) if pe else None
            pannes.append(f"{name} injoignable ({len(new)} lots repris)")
        new = [l for l in new if still_open(l, now)]
        lots += new
        if ev:
            events.append(ev)
    if paq["etat"] == "a_analyser":
        open(os.path.join(out, "paquette.html"), "w", encoding="utf-8").write(paq_html)
    for name in ("Encan Atlas", "Atlas : appel d'offres", "CAG (via Atlas)"):
        if not any(e["maison"] == name for e in events):
            events.append({"maison": name, "nom": "Aucun encan en cours", "url": "https://encanatlasauction.com/", "actif": False})
    lots.sort(key=lambda l: (l["finISO"] or "9999", l.get("ordre", 0), l["lot"] or ""))
    if LIENS:
        vignettes(out, lots)
        vues(out, lots)
    data = {"maj": now.isoformat(timespec="minutes"), "codePostal": "H7K 2W6", "paquette": paq["etat"],
            "evenements": events, "lots": lots}
    if os.environ.get("MAJ_AUTO"):
        data["auto"] = os.environ["MAJ_AUTO"]
    sig = lambda d: json.dumps({k: v for k, v in d.items() if k != "maj"}, ensure_ascii=False, sort_keys=True)
    changed = sig(data) != sig(prev)
    with open(os.path.join(out, "lots.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=0)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            f.write(f"change={'oui' if changed else 'non'}\n")
    for p in pannes:
        print("PANNE :", p, file=sys.stderr)
    if LIENS:
        print(f"{len(lots)} véhicules, photos en liens directs, Paquette : {paq['etat']}, "
              f"{'changements' if changed else 'aucun changement'} depuis la mise à jour précédente")
        return
    keep = {p for l in lots for p in l["photos"]}
    files = [{"as": "lots.json", "path": os.path.abspath(os.path.join(out, "lots.json"))}]
    for p in sorted(keep - existing):
        if os.path.exists(os.path.join(out, p)):
            files.append({"as": p, "path": os.path.abspath(os.path.join(out, p))})
    remove = sorted(p for p in existing if p.startswith("photos/") and p not in keep)
    json.dump({"files": files, "remove": remove}, open(os.path.join(out, "publish.json"), "w"), ensure_ascii=False, indent=1)
    print(f"{len(lots)} véhicules, {len(files) - 1} nouvelles photos, {len(remove)} photos à retirer, Paquette : {paq['etat']}")


if __name__ == "__main__":
    main()
