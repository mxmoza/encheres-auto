#!/usr/bin/env python3
"""Prépare la copie Claude du site : voitures seulement, encans ouverts aux particuliers.

Utilisation :
    python3 outils/copie_claude.py SORTIE EXISTANTS

SORTIE     dossier où écrire index.html, lots.json, photos/ et publish.json
EXISTANTS  fichier texte : les chemins déjà servis par l'artifact, un par ligne
           (ceux que donne list_files). Fichier vide ou absent : tout est envoyé.

Le script lit les données du site en ligne (le robot GitHub les met à jour toutes
les 2 heures), garde les voitures (« Auto / camionnette ») des encans ouverts aux
particuliers, télécharge seulement les photos qui manquent, construit la page de
la copie à partir de index.html et écrit publish.json :
    {"lots", "nouveaux", "parts": [{"files": [{"as", "path"}], "remove": [...]}, ...]}
Chaque partie a au plus 250 fichiers : une partie = un appel publish_files.
"""
import json, os, re, sys, urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
import maj_encans as M  # noqa: E402

SITE = "https://mxmoza.github.io/encheres-auto/"
# Réservés aux courtiers ou aux concessionnaires : jamais dans la copie.
EXCLUS = re.compile(r"copart|\biaa\b|openlane|adesa", re.I)
TYPE = "Auto / camionnette"
MAX_PH = 6
FIXES = ["index.html", "lots.json", "manifest.webmanifest",
         "icone-32.png", "icone-180.png", "icone-192.png", "icone-512.png"]


def donnees():
    try:
        with urllib.request.urlopen(SITE + "lots.json", timeout=60) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:  # repli : la copie du dépôt
        print("site en ligne illisible, lots.json du dépôt utilisé :", e)
        with open(os.path.join(ICI, "..", "lots.json"), encoding="utf-8") as f:
            return json.load(f)


def page(src):
    """index.html du site -> page de la copie (sans favori, sans Copart, IAA ni OPENLANE)."""
    s = src

    def sans_ligne(sub):
        nonlocal s
        lignes = s.split("\n")
        assert sum(sub in l for l in lignes) == 1, sub
        s = "\n".join(l for l in lignes if sub not in l)

    sans_ligne('<a href="https://www.openlane.ca/fr/"')
    sans_ligne("<li><b>Copart</b> (Montréal) et <b>IAA</b>")
    sans_ligne("<li><b>OPENLANE :</b>")
    a = s.index('<section id="a-fav">')
    a = s.rindex("\n", 0, a) + 1
    b = s.index("</section>", a) + len("</section>\n")
    s = s[:a] + s[b:]
    # code du favori : de son commentaire jusqu'à la ligne de la version Claude
    a = s.index("/* ---------- favori « + Suivi encan »")
    b = s.index('if(window.claude)$("a-tel").hidden=true;')
    s = s[:a] + s[b:]
    for x, y in [
        ("frais fixes seulement (OPENLANE)", "frais fixes seulement"),
        ("sert pour OPENLANE ou un autre encan.", "sert pour un autre encan ouvert aux particuliers."),
        ('<p class="kick">Encans du Québec · mise à jour toutes les 2 heures</p>',
         '<p class="kick">Copie Claude · voitures · encans ouverts aux particuliers · mise à jour toutes les 2 heures</p>'),
        ("<h2>Les autres encans, à vérifier vous-même</h2>",
         "<h2>Les autres encans ouverts aux particuliers, à vérifier vous-même</h2>"),
        ("render();\nfavOpen();", "render();"),
    ]:
        assert s.count(x) == 1, x
        s = s.replace(x, y)
    s = s.replace("<option>OPENLANE</option>", "")
    s = re.sub(r'<meta name="claude:search" content="[^"]*">',
               '<meta name="claude:search" content="Suivi d\'encans de voitures au Québec pour l\'achat-revente, '
               'limité aux encans ouverts aux particuliers (Encan Paquette, GCSurplus, véhicules saisis de Valade, '
               'Atlas, CAG, La Maison des Encans). Cartes de voitures avec photos, temps restant et total avec frais '
               'et taxes, filtres par région, marque, année et carburant, et une fiche avec le prix d\'achat idéal '
               'selon Carfax.">', s, count=1)
    assert not re.search(r"OPENLANE|Copart|\bIAA\b|favOpen|a-fav", s), "reste de Copart/IAA/OPENLANE/favori"
    return s


def main():
    out, ex = os.path.abspath(sys.argv[1]), (sys.argv[2] if len(sys.argv) > 2 else "")
    existants = set()
    if ex and os.path.exists(ex):
        existants = {l.strip() for l in open(ex, encoding="utf-8") if l.strip()}
    os.makedirs(os.path.join(out, "photos"), exist_ok=True)
    racine = os.path.join(ICI, "..")

    d = donnees()
    lots = [l for l in d["lots"] if l.get("type") == TYPE and not EXCLUS.search(l.get("encan") or "")]
    envoyer, voulues, nouveaux = list(FIXES), set(), []
    for l in lots:
        src = l.get("photosSource") or [p for p in l.get("photos", []) if p.startswith("http")]
        ph = []
        for i, u in enumerate(src[:MAX_PH], 1):
            rel = f"photos/{l['id']}-{i}.jpg"
            if rel in existants:
                ph.append(rel)
            elif M.save_photo(out, l["id"], i, u):
                ph.append(rel)
                envoyer.append(rel)
        voulues.update(ph)
        if ph and existants and not any(p in existants for p in ph):
            nouveaux.append(l.get("titre") or l["id"])
        l["photos"] = ph
        l.pop("vignette", None)
        l.pop("vues", None)
        l.pop("photosSource", None)
    ids = {l.get("evId") for l in lots}
    maisons = {l.get("encan") for l in lots}
    d["lots"] = lots
    d["evenements"] = [e for e in d["evenements"] if not EXCLUS.search(e.get("maison") or "")
                       and (e.get("id") in ids or e.get("maison") in maisons or not e.get("actif"))]
    d.pop("auto", None)
    d["copie"] = "Voitures seulement, encans ouverts aux particuliers"
    with open(os.path.join(out, "lots.json"), "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=0)
    with open(os.path.join(racine, "index.html"), encoding="utf-8") as f:
        html = page(f.read())
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(html)
    for n in FIXES[2:]:
        with open(os.path.join(racine, n), "rb") as a, open(os.path.join(out, n), "wb") as b:
            b.write(a.read())

    retirer = sorted(p for p in existants if p not in voulues and p not in FIXES)
    files = [{"as": p, "path": os.path.join(out, p)} for p in envoyer]
    parts = [{"files": files[i:i + 250], "remove": []} for i in range(0, len(files), 250)]
    parts[0]["remove"] = retirer
    res = {"lots": len(lots), "photos": len(voulues), "nouveaux": nouveaux, "parts": parts,
           "encans": sorted({(e.get("maison"), bool(e.get("actif"))) for e in d["evenements"]})}
    with open(os.path.join(out, "publish.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    print(f"{len(lots)} voitures, {len(voulues)} photos, {len(envoyer)} fichiers à envoyer, "
          f"{len(retirer)} à retirer, {len(parts)} appel(s), {len(nouveaux)} nouvelles voitures")
    for t in nouveaux[:30]:
        print("  nouveau :", t)


if __name__ == "__main__":
    main()
