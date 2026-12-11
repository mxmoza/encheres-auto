"""Sources ajoutées au catalogue : GCSurplus (gouvernement fédéral, Québec
seulement) et Valade et associés (véhicules saisis, vente sur offre).

Chaque fonction renvoie (evenement, lots, ok). ok = False si le site n'a pas
répondu : maj_encans.py reprend alors les lots de la mise à jour précédente.
Rien n'est contourné : on lit les pages publiques, comme un navigateur.
"""
import html, re, time
from datetime import datetime

GCS = "https://www.gcsurplus.ca/"
GCS_LISTE = GCS + "mn-fra.cfm?snc=wfsav&vndsld=0&sc=ach-shop&lci=&sf=ferm-clos&so=ASC&saleType=&srchtype=&hpcs={cat}&hpsr=&kws=&jstp=&str={start}&sr=1&rpp=25"
# 2300 : automobiles et camionnettes · 2310 : motos · 2320 : véhicules récréatifs · 2340 : remorques
GCS_CATS = {"2300": "", "2310": "Moto / 3 roues", "2320": "VR", "2340": "Remorque"}
VAL = "https://huissiersvalade.com"
VAL_LISTE = VAL + "/vente-sabot/"
MOIS = {m: i for i, m in enumerate(["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre",
                                     "octobre", "novembre", "decembre"], 1)}


def _plain(s):
    s = html.unescape(s or "").lower()
    return s.translate(str.maketrans("éèêëàâäîïôöùûüç", "eeeeaaaiioouuuc"))


def _text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _date(s, tz):
    """« 11-décembre-2026 @ 10 h 20 » ou « 07 JANVIER 2027, 12h00 » -> ISO."""
    t = _plain(_text(s))
    m = re.search(r"(\d{1,2})[\s-]+([a-z]+)[\s-]+(\d{4})\D+(\d{1,2})\s*h\s*(\d{2})?", t)
    if not m or m.group(2) not in MOIS:
        return ""
    try:
        return datetime(int(m.group(3)), MOIS[m.group(2)], int(m.group(1)), int(m.group(4)), int(m.group(5) or 0),
                        tzinfo=tz).isoformat()
    except ValueError:
        return ""


def _money(s):
    m = re.search(r"\$\s*([\d,]+(?:\.\d+)?)", s or "")
    return float(m.group(1).replace(",", "")) if m else None


def _pairs(page):
    """Paires <dt>libellé</dt><dd>valeur</dd> d'une page (1re occurrence de chaque libellé)."""
    d = {}
    for k, v in re.findall(r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", page, re.S):
        k = _text(k).rstrip(" : ").strip()
        if k and k not in d:
            d[k] = v
    return d


def _ville(s):
    """« Montreal,QC » -> « Montréal »."""
    v = _text(s).split(",")[0].strip()
    v = " ".join(w[:1].upper() + w[1:] for w in v.split())
    return {"Montreal": "Montréal", "Quebec": "Québec", "La Jacques Cartier": "La Jacques-Cartier"}.get(v, v)


def _fuel(engine):
    e = (engine or "").upper()
    if re.search(r"ELECTRIC|ÉLECTRIQUE", e) and not re.search(r"GAS|HYBRID", e):
        return "Électrique"
    if "HYBRID" in e:
        return "Hybride rechargeable" if re.search(r"PLUG|PHEV", e) else "Hybride"
    if re.search(r"DIESEL|\bDSL\b|TURBO DIESEL", e):
        return "Diesel"
    if re.search(r"\bGAS\b|FLEX|FFV|ESSENCE", e):
        return "Essence"
    return ""


def _mk(m):
    m = (m or "").strip()
    return m.upper() if m.upper() in ("GMC", "RAM", "BMW", "KIA", "JMS", "J.M.S.", "MINI") and m.upper() != "KIA" else (m.title() if m.isupper() else m)


def _drive(s):
    s = _plain(s)
    if re.search(r"chaine|chenille", s):
        return ""
    if re.search(r"integrale|4x4|4 x 4|quatre|4 roues|4rm|awd|4wd", s):
        return "Intégrale ou 4x4"
    if "avant" in s or "fwd" in s:
        return "Traction avant"
    if "propulsion" in s or "arriere" in s or "rwd" in s:
        return "Propulsion arrière"
    return _text(s)


def gcsurplus(get, tz, category, raison_flags, max_photos):
    ev = {"id": "gcsurplus-qc", "maison": "GCSurplus", "nom": "Ventes du gouvernement du Canada au Québec",
          "url": GCS + "mn-fra.cfm?snc=wfsav&vndsld=0&sc=ach-shop&hpcs=2300", "actif": True}
    items, ok = {}, False
    for cat, typ in GCS_CATS.items():
        for start in range(1, 400, 25):
            page = get(GCS_LISTE.format(cat=cat, start=start))
            if page is None:
                break
            ok = True
            rows = re.findall(r'<a href="(mn-fra\.cfm\?snc=wfsav&amp;sc=enc-bid&amp;scn=(\d+)&amp;lcn=(\d+)[^"]*frmsr=1[^"]*)">\s*(.*?)<span class="hideIt">'
                              r'(.*?)Emplacement :\s*</dt>\s*<dd[^>]*>(.*?)</dd>', page, re.S)
            for href, scn, lcn, title, _, loc in rows:
                if re.search(r",\s*QC\b", _text(loc)) and lcn not in items:
                    items[lcn] = (html.unescape(href), _text(title), _ville(loc), typ)
            if f"str={start + 25}&" not in page.replace("&amp;", "&") or not rows:
                break
            time.sleep(0.3)
    if not ok:
        return ev, [], False
    lots = []
    for lcn, (href, title, ville, typ) in items.items():
        url = GCS + href
        page = get(url)
        if page is None:
            continue
        P = _pairs(page)
        g = lambda k: _text(P.get(k, ""))
        fin = _date(P.get("Date de clôture", ""), tz)
        cur = _money(re.search(r'id="currentBidId[^"]*"[^>]*>([^<]*)', page).group(1)) if re.search(r'id="currentBidId', page) else _money(g("Soumission courante (CAD)"))
        nxt = re.search(r'id="openBidMin">([^<]*)', page)
        inc = re.search(r'id="openBidIncr">([^<]*)', page)
        mini = _money(nxt.group(1)) if nxt else _money(g("Enchère min."))
        ym = re.search(r"\b((?:19|20)\d\d)\b", g("Année") or title)
        year = int(ym.group(1)) if ym else None
        if not year:
            continue  # pas un véhicule (tondeuse, équipement...)
        name = re.sub(r",?\s*\b(?:19|20)\d\d\b.*$", "", title).strip()
        make = g("Marque") or (name.split()[0] if name else "")
        model = g("Modèle") or name[len(make):].strip()
        vin = re.sub(r"[^A-HJ-NPR-Z0-9]", "", g("NIV/No. de série").upper())
        odo = re.search(r"([\d\s,]+)\s*(KM|MI)", g("Odomètre").upper())
        km = None
        if odo:
            km = int(re.sub(r"\D", "", odo.group(1)) or 0)
            if odo.group(2) == "MI":
                km = round(km * 1.609)
        engine = g("Type de moteur")
        details = [x for x in [
            ["Moteur", engine], ["Carburant", _fuel(engine)], ["Transmission", "" if re.search(r"aucune donn", g("Transmission"), re.I) else g("Transmission")],
            ["Traction", _drive(g("Chaîne cinématique"))], ["Carrosserie", g("Style de carrosserie").capitalize()],
            ["Vente / lot", g("Vente / Lot")]] if x[1]]
        obs = re.findall(r"<li[^>]*>(.*?)</li>", P.get("Observations", ""), re.S)
        desc = " ".join(_text(o).rstrip(".") + "." for o in obs if _text(o)) or _text(P.get("Observations", ""))
        desc = re.sub(r"\s+", " ", desc).strip()[:1500]
        raison, flags = raison_flags(title + " . " + desc)
        if re.search(r"ne d[ée]marre pas", desc, re.I) and "Ne démarre pas" not in [f[0] for f in flags]:
            flags.append(["Ne démarre pas", "neg"])
        if re.search(r"t[ée]moin d.anomalie du moteur est allum", desc, re.I) and "Témoin moteur allumé" not in [f[0] for f in flags]:
            flags.append(["Témoin moteur allumé", "neg"])
        imgs = []
        for p in re.findall(r'/ic-ci/images/[\w-]+\.jpg', page):
            if p not in imgs:
                imgs.append(p)
        photos = [GCS.rstrip("/") + p for p in imgs[:max_photos]]
        lots.append({
            "id": f"gcs-{lcn}", "encan": "GCSurplus", "evId": ev["id"], "evenement": ev["nom"], "lot": g("Vente / Lot").split(" - ")[-1].strip(),
            "titre": f"{year} {_mk(make)} {model}".strip() + (" (pour pièces)" if re.search(r"pour pi[eè]ces", title, re.I) else ""),
            "annee": year, "marque": _mk(make), "modele": model,
            "type": "Motoneige" if re.search(r"motoneige|vtt|quad|c[oô]te.{0,3}c[oô]te", title + " " + g("Style de carrosserie"), re.I) else (typ or category(f"{year} {make} {model}")), "vin": vin if len(vin) == 17 else "",
            "km": km, "prix": cur if cur else None, "mises": None, "misesInconnues": bool(cur),
            "miseDepart": None if cur else mini, "miseMin": mini, "increment": _money(inc.group(1)) if inc else None,
            "reserve": "", "finISO": fin, "finApres": True,
            "lieu": ville, "adresse": "Centre de GCSurplus : 2350, rue Dickson, Montréal" if ville == "Montréal" else "",
            "lieuCarte": "2350 rue Dickson, Montréal, QC H1N 2H9" if ville == "Montréal" else f"{ville}, QC",
            "details": details, "description": desc, "raison": raison or "Surplus du gouvernement du Canada", "drapeaux": flags,
            "url": url, "fmode": "pct", "frais": 0, "photos": photos, "photosSource": list(photos),
        })
        time.sleep(0.3)
    fins = sorted(l["finISO"] for l in lots if l["finISO"])
    ev.update(finISO=fins[0] if fins else "", lots=len(items), vehicules=len(lots), actif=bool(lots))
    return ev, lots, True


def valade(get, tz, category, raison_flags, max_photos):
    ev = {"id": "valade-sabot", "maison": "Valade (véhicules saisis)", "nom": "Vente de véhicules saisis, sur offre",
          "url": VAL_LISTE, "actif": True}
    page = get(VAL_LISTE)
    if page is None:
        return ev, [], False
    lots = []
    for slug, title in re.findall(r'<article id="[^"]*" class="[^"]*vehicle-offer-card[^"]*"[^>]*>.*?<h3[^>]*><a href="(/produit/[^"]+)"[^>]*>(.*?)</a>', page, re.S):
        title = _text(title)
        url = VAL + slug
        det = get(url)
        if det is None:
            continue
        lab = {k: _text(v) for k, v in _pairs(det).items()}
        g = lambda k: lab.get(k, "")
        strip = lambda s: re.sub(r"^\s*[A-Z]{1,4}\s*-\s*", "", s or "").strip()
        clean_t = strip(re.sub(r"\s*\([\d-]+\)\s*$", "", title))
        m = re.search(r"\b((?:19|20)\d\d)\b", g("Année") or clean_t)
        year = int(m.group(1)) if m else None
        make = strip(g("Marque")) or (clean_t.split()[0] if clean_t else "")
        model = g("Modèle") or re.sub(r"\b(?:19|20)\d\d\b", "", clean_t[len(make):]).strip()
        vin = re.sub(r"[^A-HJ-NPR-Z0-9]", "", g("Numéro d'identification du véhicule").upper())
        dossier = g("Dossier") or (re.search(r"\(([\d-]+)\)", title).group(1) if re.search(r"\(([\d-]+)\)", title) else "")
        fin = _date(g("Date limite pour les offres") or "", tz)
        if not fin:
            m = re.search(re.escape(title[:20]) + r".*?Date limite:\s*</strong>\s*([^<]+)", page, re.S)
            fin = _date(m.group(1), tz) if m else ""
        cle = g("Clef du véhicule")
        imgs = []
        for p in re.findall(r'/wp-content/uploads/vehicles/[\w.-]+\.(?:jpe?g|png|webp)', det):
            if p not in imgs:
                imgs.append(p)
        photos = [VAL + p for p in imgs[:max_photos]]
        flags = []
        if cle and re.search(r"non", cle, re.I):
            flags.append(["Pas de clé", "neg"])
        make_t = _mk(make)
        model_t = model.title() if model.isupper() and len(model) > 3 and not re.search(r"\d", model) else model
        lots.append({
            "id": f"valade-{dossier or slug.strip('/').split('/')[-1]}", "encan": "Valade (véhicules saisis)", "evId": ev["id"],
            "evenement": ev["nom"], "lot": dossier, "titre": f"{year or ''} {make_t} {model_t}".strip(),
            "annee": year, "marque": make_t, "modele": model_t, "type": category(f"{year or ''} {make} {model}"),
            "vin": vin if len(vin) == 17 else "", "km": None, "prix": None, "mises": None, "surOffre": True,
            "reserve": "", "finISO": fin, "lieu": "Montréal",
            "adresse": "Remorquage Météor : 9405, boul. Saint-Michel, Montréal", "lieuCarte": "9405 boulevard Saint-Michel, Montréal, QC H1Z 4G9",
            "details": [x for x in [["Clé", cle], ["Dossier", dossier]] if x[1]],
            "description": "Vente sous contrôle de justice, de gré à gré, sans garantie légale. Visite le mercredi avant la vente, de 13 h à 15 h. "
                           "Le gagnant paie dans l'heure par virement Interac et récupère le véhicule le jour même avant 16 h "
                           "(sinon 28,74 $ par jour d'entreposage).",
            "raison": "Véhicule saisi (sabot de Denver)", "drapeaux": flags,
            "url": url, "fmode": "pct", "frais": 0, "photos": photos, "photosSource": list(photos),
        })
        time.sleep(0.3)
    fins = sorted(l["finISO"] for l in lots if l["finISO"])
    ev.update(finISO=fins[0] if fins else "", lots=len(lots), vehicules=len(lots), actif=bool(lots))
    return ev, lots, True


MDE = "https://live.encans.pro"
MARQUES = ("acura|alfa romeo|audi|bmw|buick|cadillac|chevrolet|chevy|chrysler|dodge|fiat|ford|genesis|gmc|honda|hummer|hyundai|"
           "infiniti|jaguar|jeep|kia|land rover|lexus|lincoln|mazda|mercedes|mini|mitsubishi|nissan|pontiac|porsche|ram|saturn|"
           "smart|subaru|suzuki|tesla|toyota|volkswagen|vw|volvo|polaris|ski-doo|can-am|yamaha|harley|kawasaki|arctic cat|kenworth|"
           "peterbilt|freightliner|mack|hino|isuzu")
VEH = re.compile(r"\b(?:19[5-9]\d|20[0-3]\d)\b.{0,40}\b(?:" + MARQUES + r")\b|\b(?:" + MARQUES + r")\b.{0,40}\b(?:19[5-9]\d|20[0-3]\d)\b"
                 r"|\b(?:voiture|automobile|camionnette|camion|motocyclette|moto|motoneige|vtt|roulotte|remorque|véhicule|vehicule)\b",
                 re.I)
JOUETS = re.compile(r"miniature|jouet|mod[eè]le r[ée]duit|die.?cast|hot wheels|dinky|tonka|matchbox|échelle|1/\d\d|affiche|plaque|"
                     r"livre|revue|enseigne|pièce de monnaie|monnaie|billet|timbre|carte|bijou|montre|figurine|dollars?|cents?|\bonces?\b|lingot|médaille|medaille", re.I)


def maison_encans(get, tz, category, raison_flags, max_photos):
    """La Maison des Encans (4556, rue de Rouen) : surtout des objets. On lit chaque catalogue
    et on garde seulement les lots qui sont de vrais véhicules (année + marque, ou « voiture »...)."""
    ev = {"id": "maison-encans", "maison": "La Maison des Encans", "nom": "Aucun véhicule dans les encans en cours",
          "url": MDE + "/encans", "actif": False}
    page = get(MDE + "/encans")
    if page is None:
        return ev, [], False
    lots = []
    seen = set()
    for m in re.finditer(r'<h4 class="media-heading date"[^>]*>(.*?)</h4>\s*<h4 class="media-heading title"[^>]*><a href="(/vendeur/[^"]+/catalogue/(\w+))"[^>]*>(.*?)</a>', page, re.S):
        when, href, aid, title = _text(m.group(1)), m.group(2), m.group(3), _text(m.group(4))
        if aid in seen:
            continue
        seen.add(aid)
        try:
            fin = datetime.strptime(re.sub(r"\s*E[SD]T\s*$", "", when), "%A, %B %d, %Y %I:%M %p").replace(tzinfo=tz).isoformat()
        except ValueError:
            fin = ""
        cat = get(MDE + href)
        if cat is None:
            continue
        pct = re.search(r"(\d{1,2}(?:[.,]\d+)?)\s*%\s*de frais", _text(cat), re.I)
        for m2 in re.finditer(r'<strong[^>]*><a href="(/(?:seller|vendeur)/[^"]+/lot/(\w+))"[^>]*>(.*?)</a></strong>(?:<br[^>]*>)?(?:<div[^>]*>(.*?)</div>)?', cat, re.S):
            lhref, lid, ltitle, ldesc = m2.group(1), m2.group(2), m2.group(3), m2.group(4) or ""
            im = re.findall(r'<img[^>]*src="([^"]+)"', cat[max(0, m2.start() - 700):m2.start()])
            img = im[-1] if im else ""
            txt = _text(ltitle) + " " + _text(ldesc)
            if not VEH.search(txt) or JOUETS.search(txt):
                continue
            ym = re.search(r"\b(19[5-9]\d|20[0-3]\d)\b", txt)
            mk = re.search(r"\b(" + MARQUES + r")\b", txt, re.I)
            photo = ("https:" + html.unescape(img).split("?")[0]) if img and img.startswith("//") else ""
            name = _text(ltitle)[:120]
            raison, flags = raison_flags(txt)
            lots.append({
                "id": f"mde-{lid}", "encan": "La Maison des Encans", "evId": ev["id"], "evenement": title[:120], "lot": "",
                "titre": name, "annee": int(ym.group(1)) if ym else None, "marque": _mk(mk.group(1)) if mk else "",
                "modele": "", "type": category(name), "vin": "", "km": None, "prix": None, "mises": None, "reserve": "",
                "finISO": fin, "finApres": True, "lieu": "Montréal", "adresse": "La Maison des Encans : 4556, rue de Rouen, Montréal",
                "lieuCarte": "4556 rue de Rouen, Montréal, QC H1V 3V9", "details": [], "description": _text(ldesc)[:1500],
                "raison": raison, "drapeaux": flags, "url": MDE + lhref, "fmode": "pct",
                "frais": float(pct.group(1).replace(",", ".")) if pct else 15.0,
                "photos": [photo] if photo else [], "photosSource": [photo] if photo else [],
            })
        time.sleep(0.3)
    if lots:
        fins = sorted(l["finISO"] for l in lots if l["finISO"])
        ev.update(nom="Encan en direct", finISO=fins[0] if fins else "", actif=True, lots=len(lots), vehicules=len(lots))
    return ev, lots, True
