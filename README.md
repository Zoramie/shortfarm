# Short Farm : moteur de YouTube Shorts autonome

Quiz de géographie en anglais (drapeaux, formes de pays, capitales, « lequel est le plus grand ? »),
**fabriqués à 100 % par code à partir de données ouvertes**, publiés automatiquement 2 fois par jour,
avec une boucle qui mesure les performances et ajuste les prochains Shorts.

```
stratégie (bandit) → quiz unique (données ouvertes) → voix + effets sonores → rendu 1080x1920
      ↑                                                                         ↓
stats YouTube (quotidien) ← journal data/videos.csv ← upload YouTube Data API v3
```

## Les 6 formats en rotation

| Type | Écran |
|---|---|
| `flag` | Drapeau, 4 réponses (les mauvaises réponses ont des drapeaux qui se ressemblent) |
| `flag_zoom` | Détail d'un drapeau qui se dézoome pendant le minuteur |
| `shape` | Silhouette du pays (contours Natural Earth) |
| `capital` | Drapeau + nom, 4 capitales de la même région |
| `higher_lower` | 2 pays, « lequel a le plus d'habitants / est le plus grand ? », chiffres révélés |
| `odd_one_out` | 4 drapeaux, « lequel n'est PAS en Afrique ? » |

Chaque vidéo : accroche en gros dès la 1re image, 6 à 10 questions de difficulté croissante
(EASY → IMPOSSIBLE), minuteur visible, révélation avec ✓ et « ding », écran « Comment your score! »,
fondu final vers la 1re image pour que la vidéo boucle.

**Garde-fous anti-« contenu répétitif » (politique YouTube juillet 2026)** : jamais deux vidéos avec le
même jeu de questions (hash dans le journal), pas de pays déjà utilisé comme réponse du même format
dans les 40 dernières vidéos, aucun format au-delà de 40 % des 10 dernières vidéos, territoires
contestés exclus, données sourcées affichées à l'écran et en description.

## Auto-amélioration

`shortfarm/strategy.py` choisit pour chaque vidéo : le format, le nombre de questions, la durée par
question et le style d'accroche. Il exploite ce qui marche (rétention moyenne normalisée + commentaires
par vue, mesurés après 48 h) et continue d'explorer 25 % du temps. Les choix sont enregistrés dans
`data/videos.csv` et les stats quotidiennes dans `data/stats.csv`, tous deux versionnés.
`python -m shortfarm report` affiche le classement par variable.

Si `ANTHROPIC_API_KEY` est fournie, Claude réécrit titre/description/tags en tenant compte de ce
rapport. Sans clé, des gabarits variés sont utilisés : la chaîne fonctionne quand même.

## Utilisation locale

```bash
sudo apt install ffmpeg espeak-ng      # ou brew install ffmpeg espeak-ng
pip install -r requirements.txt
python -m shortfarm make                       # la stratégie choisit tout
python -m shortfarm make --type shape --questions 8 --seconds 3.5
python -m shortfarm publish                    # fabrique + publie (identifiants requis)
python -m shortfarm stats                      # récupère les stats et affiche le rapport
```

La vidéo sort dans `out/<run_id>/short.mp4` (≈ 40 s de rendu pour 40 s de vidéo).

## Automatisation (GitHub Actions)

- `.github/workflows/publish.yml` : 14:00 et 20:00 UTC (15 h et 21 h à Paris), fabrique et publie
  1 Short. Sans identifiants YouTube, il fabrique seulement et met la vidéo en artefact
  téléchargeable. Lançable à la main (onglet Actions) avec un type forcé ou en « dry run ».
- `.github/workflows/stats.yml` : chaque matin, récupère les stats.

## Identifiants à fournir (secrets GitHub du dépôt)

| Secret | Obligatoire | Comment l'obtenir |
|---|---|---|
| `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` | Oui, pour publier | Voir ci-dessous |
| `ANTHROPIC_API_KEY` | Non (titres plus variés) | console.anthropic.com → API Keys |

Procédure YouTube (≈ 15 min) :
1. Crée la chaîne YouTube sur le compte Google voulu.
2. console.cloud.google.com → nouveau projet → « APIs & Services » → active **YouTube Data API v3**
   et **YouTube Analytics API**.
3. « OAuth consent screen » : type External, ajoute ton e-mail, puis **Publish app** (« In production »).
   En mode « Testing », le refresh token expire au bout de 7 jours.
4. « Credentials » → Create credentials → OAuth client ID → **Desktop app** → télécharge le JSON.
5. Sur ton ordinateur : `python scripts/get_youtube_token.py client_secret.json`, connecte-toi avec
   le compte de la chaîne, puis copie les 3 valeurs affichées dans GitHub → Settings → Secrets and
   variables → Actions.
6. **Important** : les vidéos envoyées par l'API depuis un projet Google Cloud non audité restent
   **privées**. Demande l'audit gratuit via le formulaire « YouTube API Services – Audit and Quota
   Extension » (support.google.com/youtube/contact/yt_api_form). En attendant, le pipeline tourne,
   les vidéos s'accumulent en privé et peuvent être passées en public à la main.

Quota : un upload coûte 1 600 unités sur 10 000 par jour, donc 2 Shorts/jour passent largement.

## Données et licences

- Pays, capitales, superficies : [mledoze/countries](https://github.com/mledoze/countries) (ODbL)
- Population, PIB, contours : [Natural Earth](https://www.naturalearthdata.com/) (domaine public)
- Drapeaux : [hampusborgos/country-flags](https://github.com/hampusborgos/country-flags) (domaine public)
- Police : Montserrat (SIL OFL, `assets/fonts/OFL.txt`)
- Effets sonores : générés par code. Musique : dépose des pistes libres de droits dans `assets/music/`.

Reconstruire les données : `python scripts/build_dataset.py` (nécessite `cairosvg`).

## Ajouter une langue

Ajoute un bloc dans `shortfarm/i18n.py`, copie `config/channel.yaml` avec `language: "fr"` et une voix
`fr-FR-...`, puis lance avec `SHORTFARM_CONFIG=config/channel_fr.yaml`.

## Prochaines étapes

- Voix : désactivée pour l'instant (`tts.engine: none`) ; repasser à `edge` pour une voix neuronale gratuite.
- Compilation longue hebdomadaire (« 100 Flags Quiz: Easy to Impossible ») dès ~20 Shorts.
- Format « Guess the US state » (contours Natural Earth admin-1).
- Rapport hebdo rédigé par Claude à partir de `strategy.report()`.
