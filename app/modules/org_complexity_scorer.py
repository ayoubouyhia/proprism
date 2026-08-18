"""
org_complexity_scorer.py — ProPrism
=====================================
Score de complexité organisationnelle : le facteur humain.

Ce que les modèles ML ne capturent pas :
coordination d'équipe, parties prenantes, gestion du changement.

Bases théoriques :
    - Loi de Metcalfe : n*(n-1)/2 canaux de communication pour n personnes
    - PROSCI / ADKAR : seuils de conduite du changement (500+ utilisateurs)
    - Scaled Agile (SAFe/LeSS) : nécessaire au-delà de 8–10 personnes en Agile

    predictions : dict avec clés 'duree_jours' et 'cout_mad' (sortie predictor.predict())
"""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class OrgComplexityResult:
    score: int          # 0–100 (100 = très complexe organisationnellement)
    niveau: str         # Faible / Modérée / Élevée / Très élevée
    couleur_hex: str
    facteurs: list[str] = field(default_factory=list)
    recommandations: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)


def compute_org_complexity(features: dict, predictions: dict) -> OrgComplexityResult:
    """
    Calcule le score de complexité organisationnelle (0–100).
    Contrairement au risque, un score élevé ici = coordination difficile,
    pas nécessairement un projet voué à l'échec.
    """
    score = 0
    facteurs = []
    recs = []
    details = {}

    taille_equipe   = max(int(features.get("taille_equipe", 6)), 1)
    nb_utilisateurs = int(features.get("nb_utilisateurs", 500))
    nb_livrables    = int(features.get("nb_livrables", 12))
    integration_ext = int(features.get("integration_externe", 0))
    migration       = int(features.get("migration_donnees", 0))
    methodologie    = features.get("methodologie", "Agile")
    nb_modules      = int(features.get("nb_modules", 8))
    duree_predite   = float(predictions.get("duree_jours", 90))  # clé réelle

    # ── 1. Charge de communication — Loi de Metcalfe (max 30 pts) ──────────
    # n personnes → n*(n-1)/2 canaux de communication à gérer
    canaux = (taille_equipe * (taille_equipe - 1)) / 2
    details["canaux_communication"] = int(canaux)

    if canaux <= 3:        # ≤ 3 personnes
        pts_comm = 4
    elif canaux <= 10:     # 4–5 personnes
        pts_comm = 11
    elif canaux <= 21:     # 6–7 personnes
        pts_comm = 19
    elif canaux <= 36:     # 8–9 personnes
        pts_comm = 25
    else:                  # 10+ personnes — 45 canaux pour 10 pers.
        pts_comm = 30
        facteurs.append(
            f"Grande équipe ({taille_equipe} pers.) : "
            f"{int(canaux)} canaux de communication à coordonner (Loi de Metcalfe)"
        )
        recs.append(
            "Structurer l'équipe en feature teams pour réduire la charge de coordination. "
            "Envisager SAFe ou LeSS si l'équipe dépasse 10 personnes."
        )
    score += pts_comm

    # ── 2. Impact utilisateurs / gestion du changement (max 25 pts) ────────
    # PROSCI : conduite du changement formelle nécessaire à partir de ~500 utilisateurs
    details["nb_utilisateurs"] = nb_utilisateurs

    if nb_utilisateurs >= 2_000:
        pts_users = 25
        facteurs.append(
            f"Impact massif : {nb_utilisateurs} utilisateurs affectés — "
            "plan de conduite du changement obligatoire"
        )
        recs.append(
            "Déployer un plan de conduite du changement complet : "
            "formation, communication interne, référents métier, support post-go-live."
        )
    elif nb_utilisateurs >= 500:
        pts_users = 18
        facteurs.append(
            f"{nb_utilisateurs} utilisateurs impactés — "
            "conduite du changement fortement recommandée (seuil PROSCI)"
        )
        recs.append("Planifier des sessions de formation et un support utilisateur post-déploiement.")
    elif nb_utilisateurs >= 100:
        pts_users = 11
    elif nb_utilisateurs >= 30:
        pts_users = 6
    else:
        pts_users = 2
    score += pts_users

    # ── 3. Complexité des interfaces externes (max 20 pts) ──────────────────
    pts_ext = 0
    if integration_ext:
        pts_ext += 12
        facteurs.append("Intégrations systèmes tiers — coordination inter-équipes nécessaire")
    if migration:
        pts_ext += 8
        facteurs.append("Migration de données — recette technique et validation métier intensive")
    if integration_ext and migration:
        recs.append(
            "Intégration + migration simultanées : nommer un architecte d'intégration dédié "
            "pour coordonner les deux chantiers."
        )
    score += min(pts_ext, 20)

    # ── 4. Densité de jalons / livrables (max 15 pts) ──────────────────────
    if duree_predite > 0:
        freq = nb_livrables / (duree_predite / 20)   # livrables par mois ouvrable
        details["frequence_livrables_par_mois"] = round(freq, 1)

        if freq > 4.0:
            score += 15
            facteurs.append(
                f"Cadence de livrables très soutenue ({freq:.1f}/mois) — "
                "charge de validation client élevée"
            )
            recs.append("Réduire la fréquence des livrables ou automatiser les processus de validation.")
        elif freq > 2.5:
            score += 10
        elif freq > 1.5:
            score += 5
        else:
            score += 2

    # ── 5. Adéquation méthodologie / taille (max 10 pts) ───────────────────
    if methodologie == "Agile" and taille_equipe >= 10:
        score += 9
        facteurs.append(
            "Agile sur grande équipe sans cadre Scaled Agile (SAFe/LeSS) "
            "génère une complexité organisationnelle accrue"
        )
        if "Envisager SAFe" not in " ".join(recs):
            recs.append("Envisager SAFe ou LeSS pour les équipes Agile de 10+ personnes.")
    elif methodologie == "Waterfall" and nb_modules >= 12:
        score += 6
        facteurs.append(
            f"Waterfall sur périmètre large ({nb_modules} modules) — "
            "risque de rigidité organisationnelle"
        )
        recs.append("Envisager une approche Hybride pour garder de la flexibilité sur le périmètre.")
    else:
        score += 2

    score = max(0, min(100, score))

    if score >= 75:
        niveau, hex_c = "Très élevée", "#991b1b"
    elif score >= 55:
        niveau, hex_c = "Élevée",      "#dc2626"
    elif score >= 35:
        niveau, hex_c = "Modérée",     "#ea580c"
    else:
        niveau, hex_c = "Faible",      "#16a34a"

    if not recs:
        recs.append(
            "Complexité organisationnelle maîtrisable. "
            "Maintenir une communication régulière entre équipe et parties prenantes."
        )

    return OrgComplexityResult(
        score=score,
        niveau=niveau,
        couleur_hex=hex_c,
        facteurs=facteurs,
        recommandations=recs,
        details=details,
    )
