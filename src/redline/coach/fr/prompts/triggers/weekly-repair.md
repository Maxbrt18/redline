Le programme de la semaine {detail} est absent ou invalide :
aucune séance ne peut être prescrite tant qu'il ne l'est pas.
1. Lis `redline week-plan show --week {detail}` (son code de sortie vaut `check`), le
   registre récent avec
   `redline ledger --week {detail}`, et le brouillon du moteur, écrit depuis la version du
   cycle qui tient la semaine : `redline week-plan draft --week {detail}`.
2. Pars du brouillon pour les jours restants : `redline week-plan revise --week {detail}
   --input` ; sa réponse vaut `check`. Une séance qui en diffère garde son `id` et porte son
   entrée `changes` ; une coupe sous le plancher ou une séance clé retirée porte sa
   `restriction` (`rule` et `fact`). Les contrôles datés en vigueur restent.
   La révision porte sa `decision` : ce qui a tranché et les options écartées.
3. Écris un message court : la suite de la semaine est prête, en une ou deux phrases.
   Ne raconte ni panne ni outil ; le service joint lui-même les séances.
