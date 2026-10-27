# Cuisson à la vapeur

Statut : à faire — demandée le 2026-10-27

## Le manque

Le moteur ne connaît qu'une cuisson : `Cooking`, « boiling in water that is
thrown away, then drained » (`zyfenutri/transforms.py`). Ses coefficients
viennent de bilans graine → tempeh **à l'eau bouillante** ([12, p. 188-196],
[15, tables 1-2]) : sucres (−44 %), protéines (−8 %) et minéraux (−2 %) partent
dans une eau qu'on jette, égouttage compris.

Or certains substrats se cuisent **à la vapeur** (par exemple des lentilles
vertes : 4 min à l'eau, ou 8 min à la vapeur). À la vapeur, le grain ne baigne
pas dans l'eau et aucune eau de cuisson n'est jetée : le lessivage des
composés solubles est bien plus faible. Calculer une cuisson vapeur avec
`Cooking` **sous-estime** sucres, protéines et minéraux — donc ce qui finit
sur la déclaration.

## La demande

Une étape **`Steaming`** (minutes), au même rang que `Cooking` dans le
`PIPELINE`, choisie par ingrédient :

- **contrat** : un mode de cuisson par ingrédient, à côté de
  `cooking_minutes` — par exemple `cooking_mode: "water" | "steam"`, défaut
  `"water"` pour que les documents existants donnent **exactement** le même
  résultat. Évolution du contrat versionné : mineure si le champ est
  facultatif avec ce défaut ;
- **libellé** rendu à l'utilisateur, en français : « Cuisson vapeur N min » ;
- **coefficients** propres, sur le modèle `Loss = (perte max, τ)`.

## 🛑 Les coefficients doivent être sourcés

C'est le cœur du travail, et la raison du p2 plutôt que d'un correctif rapide.
Suivre `zyfenutri-evidence` : chaque coefficient porte sa source, ou est
déclaré `HYPOTHESIS` avec son raisonnement.

- Chercher des mesures de rétention **vapeur vs ébullition** sur des
  légumineuses (sucres solubles, protéines, minéraux) ; à défaut, sur des
  légumes, en le disant.
- Une hypothèse prudente acceptable en attendant : sucres et minéraux
  conservés (perte ≈ 0), protéines à perte faible — à documenter comme telle
  dans `refs/transformations.md`, avec ce qui la ferait réviser.
- ⚠️ Ne pas reprendre les coefficients de `Cooking` : ils comptent l'égouttage
  d'une eau qu'on jette, qui n'existe pas ici.

## À vérifier en implémentant

- tests : un document sans `cooking_mode` donne le même résultat qu'avant
  (non-régression) ; une cuisson vapeur conserve plus qu'une cuisson à l'eau de
  même durée ;
- l'application web : choix du mode à côté de la durée ;
- `refs/methode.md`, `refs/transformations.md`, les deux README (synchronisés).
