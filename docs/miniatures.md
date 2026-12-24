# Miniatures des vidéos longues : doctrine (18/12/2026)

Demande de Nils (18/12) : « nos miniatures ne sont pas belles et ça ne clique pas, il faut résoudre ça pour toutes
les prochaines vidéos ». Ce document est la référence de l'agent miniatures (`.claude/agents/miniatures.md`).

## Point de départ mesuré (Studio, depuis la publication, relevé le 18/12 à 11 h 30 Paris)

| Longue | Miniature | Impressions | Taux de clics | Vues engagées |
|---|---|---|---|---|
| Guess 100 Flags (13/12) | grille 15 drapeaux | 19,5 k | 4,7 % | 910 |
| Guess 100 Flags (14/12) | grille 15 drapeaux | 11,2 k | 4,6 % | 513 |
| Without Vowels (15/12) | « _T_LY » | 6,9 k | 3,1 % | 215 |
| 100 Capitals (16/12) | Japon → Tokyo | 7,2 k | 2,5 % | 179 |
| Math 100 (17/12) | 11 + 12 = ? | 2,2 k | 5,5 % | 123 |
| Odd One Out (17/12) | grille de F, intrus jaune | 2,0 k | 3,2 % | 68 |

YouTube montre ces vidéos (85 % des vues viennent des « suggestions », à côté de Quiz Blitz, Quiz Dino…), mais
95 à 97 personnes sur 100 passent. Chaque point de taux de clics en plus = environ +20 à +40 % de vues.

## Ce qui ne va pas dans nos miniatures (comparaison avec 24 miniatures de leaders, 18/12)

Le cadre (bandeau rouge, fond bleu, A/B/C) est déjà celui des leaders. Ce qui manque est DANS le cadre :
1. **L'énigme est trop facile** : Japon → Tokyo, 11 + 12, _T_LY. On sait la réponse sans cliquer : aucune raison de
   cliquer. Les leaders montrent une question où l'on HÉSITE (« 9 + 9 = 99 ? », le drapeau caché dans le riz).
2. **Pas de piège ni de tension** : rien ne dit « attention, tu vas te tromper ».
3. **Des blancs vides et des couleurs plates** : grandes cartes blanches, drapeau pastel, fond uni.
4. **Toutes nos miniatures se ressemblent** : quelqu'un qui a déjà ignoré l'une ignore les suivantes.
5. **Le bandeau répète le titre** au lieu d'ajouter une promesse.
6. **Aucun test** : on publie une seule image, on ne sait jamais ce qui aurait mieux marché.

## Les 7 règles (toute miniature doit les passer)

1. **Une seule idée lisible à 360 px de large** (taille réelle dans le fil). On juge sur `thumbs feed`, jamais en
   plein écran.
2. **Un doute** : la réponse évidente est fausse (Sydney / Canberra, Auckland / Wellington, « 18 + 4 × 8 » où
   la moitié répond 176), ou 4 choix qui se ressemblent (Indonésie, Monaco, Pologne, Singapour).
3. **Une promesse de difficulté ou de statut** : « 99% GET THIS WRONG », « ONLY 1% », « TOP 1% », escalier
   EASY → GENIUS. Le bandeau dit l'accroche, le titre dit le contenu : ils ne se répètent pas.
4. **Plein cadre, saturé, avec du relief** : l'énigme occupe au moins 40 % de l'image, contours noirs épais,
   ombres, dégradé radial. Pas de grand aplat blanc.
5. **Toujours tiré de la vidéo** : l'énigme montrée est posée dans la vidéo (sinon c'est du piège à clics, que
   YouTube punit avec la rétention).
6. **3 styles différents par vidéo**, testés par le test A/B natif de Studio. On ne devine plus, on mesure.
7. **Varier d'une vidéo à l'autre** : couleur de fond et style A changent selon le thème.

## Les 3 styles codés (`shortfarm/thumbs.py`)

- **A « piège »** : capitale piégée (drapeau + nom, 3 réponses, la fausse évidente entourée), ou calcul à priorité
  d'opérations, ou grille géante « odd one out » multicolore. Envoyée avec la vidéo.
- **B « sosies »** : « WHICH IS INDONESIA? » et 4 drapeaux presque identiques en grand (thèmes drapeaux).
- **C « échelle »** : « HOW SMART ARE YOU? », escalier EASY → GENIUS, la question la plus dure en aperçu.

Commandes :
- `python -m shortfarm.thumbs regen --video <ID> --out out/thumbs` : refait A/B/C d'une longue publiée (même
  graine que la vidéo, donc mêmes questions).
- `python -m shortfarm.thumbs feed out/thumbs/<ID>/*.jpg --vs <miniatures concurrentes> --out feed.jpg` : fil
  YouTube simulé pour juger à la bonne taille.

## Boucle de mesure

1. À chaque longue : A part avec la vidéo ; l'agent lance le test A/B de Studio avec A, B et C (Chrome,
   Studio > vidéo > Miniature > « Tests A/B »). YouTube répartit les impressions et garde la gagnante
   (critère : durée de visionnage).
2. À 48 h et à la fin du test : relever impressions, taux de clics et gagnant dans `data/thumb_tests.csv`.
3. Chaque lundi : le style qui gagne le plus souvent devient A par défaut ; un style qui perd 3 fois est remplacé.
   Objectif : taux de clics médian des longues au-dessus de 6 % (contre 3,9 % aujourd'hui).

## 22/12 : la grille revient en A pour les drapeaux et les logos

Analyse de toutes les vidéos : la grille « GUESS 100 FLAGS » garde le meilleur taux de clics sur gros volume (4,7 %
pour 19 654 impressions), alors que les énigmes v2 envoyées du 19 au 21/12 font 1,3 à 4,3 %. Pour `flags100` et
`logos100`, A = grille (`thumbs.v_grid`), B = énigme, C = échelle. L'ancien contexte (date, diffusion) n'est pas le
même : c'est le test A/B de Studio qui tranche.

## Style D « tableau » (23/12, idée de Nils)

Un tableau célèbre du domaine public illustre le sujet, plein cadre ; le titre en gros du côté sombre ; une bulle de BD
fait « parler » le personnage (une vraie question de la vidéo quand il y en a une). Tableaux dans `assets/paintings/`
(crédits dans CREDITS.md), réglages dans `PAINTING_FOR` de `shortfarm/thumbs.py` : drapeaux = *La Liberté guidant le
peuple* (la bulle couvre la poitrine, règles YouTube), capitales = *Les Ambassadeurs* (globes), maths = *L'École
d'Athènes*, « How Smart » = *La Joconde*. Devient la miniature A quand le thème a un tableau ; math40 garde la sienne.
Exemples : docs/miniatures/tableaux/.

### 24/12 : uniquement des tableaux viraux (demande de Nils)
Nils : « que des tableaux viraux ». Les Ambassadeurs et L'École d'Athènes sont retirés. Correspondance : drapeaux = La Liberté ; capitales et sans voyelles = La Jeune Fille à la perle ; maths et logos = Le Cri ; How Smart / culture G = La Joconde ; animaux = La Grande Vague ; Odd One Out = La Nuit étoilée. Toutes les longues publiées sont passées à ce style dans Studio le 24/12 (sauf A to Z, test en cours). Pas de nudité (Vénus, Adam écartés).

## 24/12 (suite) : chaque tableau adapté au thème

Nils : « Ok le style tableau mais bien adapter au thème du quizz le tableau ». Un tableau connu de tous, plus un élément réel de la vidéo intégré dans la scène :
drapeaux = La Liberté (drapeau) ; capitales = La Jeune Fille à la perle + carte drapeau du piège ; sans voyelles = Perle + mot à trous ; A to Z = Perle + « A B C … Z » ;
Cyberpunk = Perle étalonnée néon (fx="neon") ; maths = Le Cri + calculs à la craie dans le ciel (fx="chalk") ; logos = Joconde + carte d'un vrai logo du quiz ;
How Smart = Joconde + carte drapeau du piège ; carte = Joconde + carte du monde ; animaux = La Dame à l'hermine ; Odd One Out = La Nuit étoilée avec une étoile rouge intruse (fx="oddstar").
Paramètres v_painting : prop=(image,(x,y),angle) via prop_card()/word_tile(), fx. Images : docs/miniatures/tableaux/themes/.
