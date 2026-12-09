# Suivi enchères auto

Site personnel pour l'achat-revente de véhicules au Québec. Il suit les véhicules en vente chez **Encan Atlas**, au **CAG** (via Atlas) et chez **Encan Paquette** : photos, temps restant en direct, mise actuelle, NIV et kilométrage.

La page a trois onglets : **À vendre**, **Mes véhicules** et **Aide**. Les couleurs viennent du thème Scarlet Snow (rouge et blanc, clair ou sombre selon l'appareil).

Chaque véhicule a une **fiche** en 4 étapes :

1. combien ça coûte : prime d'acheteur, frais, TPS et TVQ ;
2. le prix d'achat idéal, calculé à partir de la valeur Carfax ;
3. à savoir avant de miser : quand, où, pourquoi il est vendu et son état ;
4. comment l'acheter.

Le bouton **Retour** du téléphone ferme la fiche sans quitter le site.

Adresse du site : **https://mxmoza.github.io/encheres-auto/** (elle s'affiche aussi dans *Settings → Pages*).

## Mise à jour automatique

- **Toutes les 2 heures**, un robot GitHub (onglet **Actions**, « Mise à jour des encans ») fait trois choses :
  - il lit les sites des encans ;
  - il écrit `lots.json` ;
  - il republie la page.

  C'est gratuit pour un dépôt public.
- **Pour une mise à jour tout de suite** : onglet **Actions**, puis « Mise à jour des encans », puis **Run workflow**.
- **Si un site d'encan ne répond pas**, le robot garde les lots de la mise à jour précédente.
- **Si la page affiche « La mise à jour a du retard »**, ouvrez l'onglet **Actions** : une croix rouge signale un échec.
- **Après 60 jours sans activité dans le dépôt**, GitHub peut mettre le robot en pause. Il vous envoie alors un courriel : cliquez **Enable workflow** dans l'onglet Actions.

## Ce qui reste à faire à la main

- **Valeur Carfax** : la fiche copie le NIV, le kilométrage et le code postal H7K 2W6. Ouvrez Carfax Canada, puis entrez les valeurs basse et haute.
- **OPENLANE** : cet encan est réservé aux concessionnaires. Ajoutez ses véhicules avec « Ajouter à la main » dans l'onglet **Mes véhicules**.
- **Prime d'acheteur de Paquette** : elle n'est pas publiée. Entrez-la quand elle est affichée sur le lot.

## Vos données

- **Vos véhicules suivis, vos valeurs Carfax et vos notes** restent dans votre navigateur. Ils ne sont pas publiés.
  - Pour les avoir sur un autre appareil : dans **Mes véhicules**, touchez **Exporter**, puis ouvrez le fichier avec **Importer** sur l'autre appareil.
- **Le dépôt est public** : tout le monde peut voir le code et le catalogue (`lots.json`). La page demande aux moteurs de recherche de ne pas l'indexer.
- **Les photos** viennent des sites des encans. Le catalogue montre une vignette légère de la première photo, faite par le robot. La visionneuse affiche les photos originales directement depuis les sites des encans.

## Sur le téléphone

- **iPhone** : dans Safari, touchez **Partager**, puis **Sur l'écran d'accueil**.
- **Android** : dans Chrome, touchez **⋮**, puis **Ajouter à l'écran d'accueil**.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | la page |
| `icone-*.png`, `manifest.webmanifest` | l'icône et le nom de l'application sur le téléphone |
| `lots.json` | le catalogue, écrit par le robot |
| `outils/maj_encans.py` | le robot (Python 3, sans module à installer avec `--liens`) |
| `.github/workflows/mise-a-jour.yml` | l'horaire du robot |
