# STOKORA — Correspondance avec les références de design

Les références ont été consultées dans le navigateur intégré, en lecture seule. **Aucune donnée privée du projet n'a été envoyée à ces services.** Aucun visuel, aucune ressource ni aucune interface tierce n'a été copié : seuls des principes de composition ont été retenus, puis adaptés à la marque STOKORA.

Les images d'origine approuvées par le propriétaire (Master Minds ERP, application mobile lavande) **ne figurent pas** dans l'espace de travail ni dans `07_REFERENCES`. Les références complémentaires ci-dessous ne sont donc **pas** présentées comme le design d'origine approuvé.

## 1. Accessibilité des références

| Réf. | Source | Statut |
|---|---|---|
| 01 Inventa | dribbble.com/shots/27876812 | Consultée (planche visible) |
| 02 Maglo | uihut.com/designs/19535, dev.to/uihut/… | Couverture seulement ; le détail du kit n'était pas lisible |
| 02 Maglo (Figma) | figma.com/community/file/1496029882992276524 | **Inaccessible** (connexion ou rendu applicatif requis) |
| 03 Orbix | dribbble.com/shots/27114868, /27075362 | Consultées |
| 04 ERP | behance.net/gallery/209786449 | Couverture seulement |
| 04 ERP (recherche) | dribbble.com/search/erp-dashboard | Liste de résultats ; aucune planche n'est retenue comme référence |
| 05 Mobile | dribbble.com/shots/27711713 | Consultée |
| 05 Mobile | dribbble.com/shots/27287547 | **Inaccessible** |
| 06 Minimaliste | dribbble.com/shots/27695175, /27790082 | Consultées |
| 07 Connexion | dribbble.com/search/split-screen-login, login-split-screen | Listes de résultats ; principe général du split-screen seulement |
| 08 Mouvement | awwwards.com, awwwards.com/websites | **Inaccessibles** |
| 08 Mouvement | gsap.com/showcase | Rendu noir dans le navigateur headless ; non exploitable |
| 08 Mouvement | gsap.com/docs/v3, gsap.com/resources/React | **Inaccessibles** depuis le navigateur. L'API utilisée (`useGSAP`, contextes, `gsap.defaults`) suit le paquet installé `@gsap/react`. |

## 2. Principe retenu → implémentation STOKORA

| Référence | Principe | Où dans STOKORA |
|---|---|---|
| 01 Inventa | Barre latérale groupée et sombre, hiérarchie produit (SKU puis catégorie), densité maîtrisée | Barre latérale midnight à 5 groupes ; cellules produit SKU + catégorie dans les tableaux A01 ; densité Confortable / Compacte |
| 02 Maglo | Grand indicateur financier, panneau sombre contrasté, proportions variées | Panneau « Valeur immobilisée en surstock » sur fond midnight ; dépense recommandée D01 en grand avec barre budgétaire |
| 03 Orbix | Tableaux opérationnels, filtres en tête, puces de statut, actions sur la ligne | `/stocks` (tri serveur, puces de filtres, panneau de détail) ; `/decisions` (file de travail, puces de statut, actions dans le panneau de revue) |
| 04 ERP | Structure de page constante (eyebrow, titre, sous-titre, filtres, provenance, contenu) | `PageHeader` et `DataContext` identiques sur toutes les routes |
| 05 Mobile | Contrôles tactiles, cartes compactes, navigation adaptée, et non un bureau rétréci | Tiroir de navigation mobile, cibles ≥ 40 px, tableaux en défilement interne, mise en page en une colonne (captures 360 et 390) |
| 06 Minimaliste | Typographie éditoriale, accent sélectif, calme | Manrope, accent indigo réservé à l'action et à la série principale, fonds clairs, sémantique rouge / ambre stricte |
| 07 Connexion | Split-screen de marque | Panneau midnight (titre « Anticipez la demande. Maîtrisez vos stocks. », 3 atouts, mention des données simulées) et formulaire sobre |
| 08 Mouvement | Entrées décalées, transitions courtes, accessibilité du mouvement | `lib/motion.ts` (voir `GSAP_MOTION_SYSTEM.md`) |

## 3. Captures avant / après

`docs/evidence/ui-redesign/before/` et `docs/evidence/ui-redesign/after/` contiennent les mêmes noms de fichiers, à comparer côte à côte. Les anciennes captures STEP-10 et STEP-12 servent de références négatives.
