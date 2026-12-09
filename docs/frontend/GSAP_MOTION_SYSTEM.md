# STOKORA — Système de mouvement GSAP

**Bibliothèques :** `gsap` 3.15.1 + `@gsap/react` (`useGSAP`, nettoyage automatique des contextes).  
**Source unique :** `services/web/src/lib/motion.ts`.

## 1. Principes

1. **transform et opacity uniquement :** aucune animation de largeur, hauteur, top/left, couleur de fond ou ombre via GSAP. La largeur de la barre latérale change instantanément ; seuls les libellés s'animent.
2. **Le mouvement sert la lecture :** il marque une entrée, un changement d'état ou une hiérarchie. Il ne décore pas.
3. **Pas d'animation de comptage :** les valeurs apparaissent directement, à leur valeur finale.
4. **Mouvement réduit respecté :** si `prefers-reduced-motion: reduce` est actif, aucune animation GSAP n'est lancée et les éléments sont à leur état final. Côté CSS, les transitions sont ramenées à 0,01 ms.
5. **Jamais bloquant :** aucune interaction n'attend la fin d'une animation. Les révélations ne masquent rien quand JavaScript est indisponible.

## 2. Jetons

| Jeton | Valeur | Usage |
|---|---|---|
| `DUR.micro` | 0,15 s | Retour sur contrôle (menu, puce) |
| `DUR.component` | 0,24 s | Composants, dialogues, signal de rafraîchissement |
| `DUR.route` | 0,38 s | Entrée de page et révélation des sections |
| `DUR.brand` | 0,9 s | Entrée de l'écran de connexion uniquement |
| `EASE.out` | `power3.out` | Défaut (`gsap.defaults`) |
| `EASE.inOut` | `power2.inOut` | Passage d'une étape à l'autre (D01) |
| `EASE.emphasis` | `expo.out` | Entrée de marque |
| `EASE.exit` | `power2.in` | Sorties |
| `STAGGER.tight` / `base` | 0,035 / 0,055 s | Listes, chronologie d'audit |

Les durées CSS `--stk-dur-*` reprennent les mêmes valeurs.

## 3. Catalogue

| Effet | Où | Implémentation |
|---|---|---|
| Transition de route | `AppShell` (contenu principal) | `useGSAP` sur `[pathname]` : `opacity 0→1`, `y 8→0`, `DUR.route` |
| Révélation des sections | Toutes les pages (`[data-reveal]`) | `usePageReveal` → `revealChildren` : décalage `STAGGER.base`, une seule fois par élément (`data-revealed`) |
| Libellés de la barre latérale | Repli et dépli | Opacité et `x` des `[data-nav-label]` ; largeur sans animation |
| Tiroir mobile, panneau de détail, dialogue | `useModal` | `xPercent ±100` (tiroirs), `scale 0.97→1` et opacité (dialogue), voile en opacité |
| Entrée de connexion | `/connexion` | Panneau de marque et formulaire en opacité et `y` ; secousse `x` en cas d'erreur ; transition de succès avant `router.replace` |
| Étapes du flux D01 | `/reapprovisionnement` | Sortie et entrée de l'étape en `x` et opacité (`EASE.inOut`) |
| Chronologie d'audit | `/decisions` | Décalage `STAGGER.tight` sur les entrées |
| Signal de rafraîchissement | `DataContext` | `refreshCue` : opacité 0,55→1 quand de nouvelles données arrivent |

## 4. Vérification

- **Mouvement réduit :** `scripts/ui/functional_ui.mjs` émule `prefers-reduced-motion: reduce` sur `/previsions` et vérifie qu'aucun `[data-reveal]` n'est en opacité < 1 ou transformé. **PASS** (0 élément).
- **Pas de contenu bloqué :** toutes les captures AFTER (`docs/evidence/ui-redesign/after/`) sont prises après stabilisation et montrent tout le contenu.
- **Long tasks :** 0 à 55 ms par route (mesure locale, voir `UI_REDESIGN_BASELINE.md`).
- **Non vérifié automatiquement :** la qualité perçue du mouvement, c'est-à-dire la fluidité ressentie et le rythme. Elle relève de la revue visuelle du propriétaire.
