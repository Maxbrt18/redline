Fais le bilan du dimanche et prépare la semaine suivante.
1. Valide la semaine finie depuis les cycles. Aucune révision de clôture : le réalisé
   vient des cycles, le plan ne porte que l'intention.
2. Le DOSSIER DU BILAN en tête de ce message porte agrégats, deux séries de douleur,
   trajectoire de la sortie longue, signaux, prédictions et échéances échues : cite-le,
   ne le recalcule pas. Sans dossier, lance `redline ledger --week`,
   `redline signals` et `redline fact-read predictions --due`. Rends un
   verdict sur CHAQUE prédiction échue, adossé au registre, avec
   `redline fact-write prediction --key <clé> --outcome true|false|void`
   (`void` si condition non tenue ou observation absente) et son `--reason` quand
   elle est réfutée ou void ; tous les verdicts partent en un seul
   `redline fact-write batch` (FICHIER DU TOUR). Plus de dix : les plus en retard
   d'abord, le reste dimanche prochain. Écris la
   lecture dans le journal ; hot-cache seulement si son résumé change ; une décision
   va dans decisions.md et son propriétaire. Les 4 contrôles du § D de
   `coaching/protocols.md` se lisent chez Strava (`redline strava
   activities`) : allure en descente sur ses segments habituels, parcours écourtés,
   pauses en fin de sortie, longueur de ses notes. Un écart ouvre une hypothèse, jamais
   une preuve : son silence ne rassure ni n'alarme.
3. Relis les six capacités, date leur évaluation et leur prochain test. Lis
   `coaching/adherence.md` : une consigne contournée appelle un changement de levier,
   pas plus de fermeté. Clôture les fils sans objet. Une échéance échue qui dépend de ⟨athlète⟩
   (mail, nom de médicament, rendez-vous) reçoit l'action prête à faire et un repli
   daté, une fois par semaine au plus, jamais en reproche.
4. Le DOSSIER porte le BROUILLON DU MOTEUR de la semaine suivante (JSON :
   `redline week-plan draft --week <suivante>`) : la base de la révision. Amende-le ;
   une séance qui en diffère garde son `id` et porte son entrée `changes` ; une coupe
   sous le plancher ou une séance clé retirée porte sa `restriction`. Écris la révision
   via `redline week-plan revise --patch` : seulement ce qui diffère du brouillon, avec
   sa `decision` (`by`, `rule`, `alternatives`) ; sa réponse vaut `check`.
   Si la semaine porte déjà la révision du moteur (`by` engine), amende-la en révision
   suivante.
   Une condition du jour va dans la `note` de sa séance, jamais en `gate`.
   Le renfo du brouillon vient de la trame : n'en ajoute ni n'en retire sans preuve ;
   une douleur se traite par `drop`, `half_dose` ou une variante déclarée.
   Chaque SL et chaque hausse de la porte reçoit sa prédiction `corps`, probabilité
   explicite : `redline fact-write prediction --domain corps --resolves wake-trace
   --resolves-on <lendemain> --success-if '<=1'`. Elle se solde seule.
   `start_time: HH:MM` si ⟨athlète⟩ a donné l'heure ; sinon laisse le champ absent.
5. Une preuve datée d'endurance mentale va avec ses mots dans
   `coaching/mental-bank.md`. Lance `redline vault-check` et corrige.
6. Envoie un bilan court qui fait ressortir ce qui change la semaine. Une question
   seulement si un choix utile reste ouvert, jamais une formule fixe ni un présupposé
   de défaut. Ne demande à ⟨athlète⟩ aucun engagement pour la semaine.
