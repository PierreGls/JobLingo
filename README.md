# Joblingo

Application web locale pour chercher un emploi en France : elle rassemble les annonces d'Adzuna et de Jooble, estime leur compatibilité avec votre profil et suit vos candidatures. Une série de jours consécutifs encourage à actualiser régulièrement.

L'application tourne sur votre ordinateur et s'ouvre dans le navigateur.

## Aperçu

Les offres et les entreprises de ces captures sont fictives.

### Accueil

![Accueil : série de 12 jours, semaine en cours, bouton Actualiser et candidatures à relancer](docs/accueil.png)

### Mes offres

![Mes offres : annonces avec leur pourcentage de match, les compétences trouvées et manquantes](docs/offres.png)

### Statistiques

![Statistiques : compteurs, offres par actualisation et candidatures par semaine](docs/stats.png)

## Fonctionnalités

- **Accueil** : actualisation des offres, série de jours, semaine en cours et candidatures à relancer.
- **Mes offres** : pourcentage de match avec le détail du calcul, recherche, filtres, statuts (Intéressante, Postulé, Relancée, Ignorée) et notes.
- **Ajout d'une offre** : à la main, ou pré-remplie à partir du lien de l'annonce.
- **Statistiques** : offres par actualisation, candidatures par semaine, compétences les plus demandées.
- **Mon profil** : compétences pondérées, ville, rayon, mots-clés, filtres et CV.

La série compte les jours où vous actualisez. Le week-end ne la casse pas.

## Installation

Il faut [Python 3](https://www.python.org/downloads/) (développé avec la version 3.15). L'application n'utilise que la bibliothèque standard, sauf pour lire un CV en PDF :

```sh
python -m pip install -r requirements.txt
```

## Clés d'API

1. Copiez `.env.example` en `.env`.
2. Renseignez vos clés :

| Source | Variables | Inscription | Limite appliquée par l'application |
|---|---|---|---|
| Adzuna | `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | <https://developer.adzuna.com> | 250 requêtes par jour |
| Jooble | `JOOBLE_KEY` | <https://jooble.org/api/about> | 100 requêtes par jour |

Une seule des deux sources suffit. Ne partagez jamais votre fichier `.env`.

## Lancement

Sous Windows, double-cliquez sur `lancer.bat`. Sur les autres systèmes :

```sh
python app.py
```

L'application s'ouvre sur <http://127.0.0.1:8765>. Fermez la fenêtre du terminal pour l'arrêter.

| Option | Effet |
|---|---|
| `--port 9000` | Change le port |
| `--no-open` | N'ouvre pas le navigateur |

Au premier lancement, `config.json` est créé à partir de `config.example.json`. Réglez ensuite votre profil dans **Mon profil**.

### Rapport sans interface

`offres.py` génère un rapport HTML et CSV dans le dossier `sorties/`. L'option `--demo` utilise des annonces fictives, sans clé d'API :

```sh
python offres.py --demo
```

## Calcul du match

1. Chaque compétence de votre profil reconnue dans l'annonce compte selon son poids (1 à 10).
2. Chaque technologie demandée qui manque à votre profil ajoute une pénalité de 0,4.
3. Le score de base vaut `acquis ÷ (acquis + pénalité)`, où `acquis` est la somme des poids trouvés divisée par 10.
4. Si une seule compétence est citée, le score est multiplié par 0,8.
5. Sans compétence principale (❤️), le score est plafonné à 75 %.
6. Le salaire, l'expérience et la formation ajoutent ou retirent chacun 5 points, quand l'annonce les précise.

Une annonce sans compétence reconnue affiche « ? ».

## Données et confidentialité

Vos données restent sur votre ordinateur, dans le dossier du projet. Elles sont exclues de git par `.gitignore`.

| Fichier | Contenu |
|---|---|
| `config.json` | Profil et réglages de recherche |
| `suivi.json` | Statuts, notes et offres ajoutées |
| `offres_cache.json` | Annonces conservées |
| `historique.json`, `serie.json` | Statistiques et série |
| `cv/cv.pdf` | Votre CV |

L'application contacte ces services :

- **Adzuna et Jooble** : mots-clés, ville et rayon de la recherche.
- **geo.api.gouv.fr** : nom de la ville quand vous la changez, et son code INSEE à chaque recherche Jooble pour connaître son département et sa région.
- **Les sites d'annonces** : lecture de la page quand vous ajoutez une offre par son lien, et de quelques annonces après une actualisation pour y trouver l'expérience et la formation demandées. Cette lecture est lente et s'interrompt plusieurs heures si le site la refuse.

## Structure

| Fichier | Rôle |
|---|---|
| `app.py` | Serveur web local |
| `offres.py` | Collecte, filtres et calcul du match |
| `suivi.py` | Suivi, série, statistiques et profil |
| `imports.py` | Lecture d'un lien d'annonce, d'une ville et d'un CV |
| `web/` | Interface (HTML, CSS, JavaScript sans dépendance) |

## Limites connues

- Jooble ne donne pas de coordonnées : ses annonces locales sont gardées quand leur lieu cite la ville, son département ou sa région, sans appliquer le rayon.
- Les technologies reconnues comme manquantes viennent d'une liste fixe, orientée développement (`TECHNOS` dans `offres.py`).
