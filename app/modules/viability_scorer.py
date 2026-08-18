"""
viability_scorer.py — ProPrism
================================
Score de viabilité économique : est-ce que le business case tient ?

Bases théoriques :
    - Benchmarks coût/utilisateur : Gartner IT Spending Reports + CHAOS Reports par secteur
    - Benchmarks durée par type : P25/P75 des projets réussis (CHAOS Reports 2020–2023)
    - Secteurs alignés avec config.py : Commerce, Education, Finance, Immobilier,
      Industrie, Public, Sante, Tech
    - Types alignés avec config.py : Data/BI, DevOps/Infra, ERP, Mobile, Web

    predictions : dict avec clés 'duree_jours' et 'cout_mad' (sortie predictor.predict())
"""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class ViabilityResult:
    score: int          # 0–100 (100 = très viable)
    niveau: str         # Risquée / Incertaine / Viable / Très viable
    couleur_hex: str
    facteurs: list[str] = field(default_factory=list)
    recommandations: list[str] = field(default_factory=list)
    details: dict = field(default_factory=dict)


# Benchmarks coût/utilisateur par secteur (MAD) — P25 / P75
# Source : Gartner IT Spending by vertical + CHAOS Reports sectoriels
# Adaptés au marché marocain (coefficient ≈ 0.35 vs marché européen)
_COUT_PAR_USER: dict[str, tuple[int, int]] = {
    "Finance":    (700,  3_500),   # Conformité, sécurité élevées
    "Sante":      (500,  2_800),   # Réglementation, interopérabilité
    "Industrie":  (400,  2_500),   # ERP industriels, IoT
    "Commerce":   (250,  1_800),   # E-commerce, CRM
    "Tech":       (300,  2_000),   # SaaS, plateformes
    "Education":  (150,  1_000),   # Budgets publics contraints
    "Immobilier": (200,  1_400),   # Portails, CRM immobilier
    "Public":     (300,  1_800),   # Administration, digitalisation
}

# Benchmarks durée par type de projet (jours ouvrables) — P25 / P75
# Source : CHAOS Reports 2020–2023, projets réussis
_DUREE_BENCHMARK: dict[str, tuple[int, int]] = {
    "ERP":          (120, 360),
    "Web":          (40,  180),
    "Mobile":       (30,  120),
    "Data/BI":      (45,  200),
    "DevOps/Infra": (20,  120),
}


def compute_viability(features: dict, predictions: dict) -> ViabilityResult:
    """
    Calcule le score de viabilité économique (0–100).
    """
    score = 0
    facteurs = []
    recs = []
    details = {}

    nb_utilisateurs = max(int(features.get("nb_utilisateurs", 500)), 1)
    budget_initial  = float(features.get("budget_initial", 500_000))
    complexite      = int(features.get("complexite", 3))
    secteur         = features.get("secteur", "Tech")
    type_projet     = features.get("type_projet", "Web")

    # Clés réelles de predictor.predict()
    cout_predit   = float(predictions.get("cout_mad", 0))
    duree_predite = float(predictions.get("duree_jours", 90))

    # ── 1. Coût par utilisateur vs benchmark secteur (max 35 pts) ──────────
    cout_par_user = cout_predit / nb_utilisateurs
    details["cout_par_utilisateur_mad"] = round(cout_par_user)

    p25, p75 = _COUT_PAR_USER.get(secteur, (300, 2_000))
    details["benchmark_secteur_mad"] = f"{p25}–{p75}"

    if p25 <= cout_par_user <= p75:
        score += 35
    elif cout_par_user < p25 * 0.5:
        score += 18
        facteurs.append(
            f"Coût/utilisateur très bas ({cout_par_user:.0f} MAD) — "
            f"risque de sous-estimation pour le secteur {secteur}"
        )
        recs.append("Vérifier que le coût/utilisateur couvre bien support et maintenance.")
    elif cout_par_user < p25:
        score += 27
    elif cout_par_user <= p75 * 1.5:
        score += 20
        facteurs.append(
            f"Coût/utilisateur ({cout_par_user:.0f} MAD) supérieur "
            f"au benchmark {secteur} (max {p75} MAD)"
        )
    else:
        score += 7
        facteurs.append(
            f"Coût/utilisateur élevé ({cout_par_user:.0f} MAD) vs benchmark "
            f"{secteur} ({p25}–{p75} MAD)"
        )
        recs.append(
            "ROI difficile à justifier. Envisager un découpage en phases "
            "pour réduire l'investissement initial."
        )

    # ── 2. Durée prédite vs benchmark type projet (max 30 pts) ─────────────
    d_min, d_max = _DUREE_BENCHMARK.get(type_projet, (40, 200))
    details["benchmark_duree_jours"] = f"{d_min}–{d_max}j"
    details["duree_predite_jours"]   = round(duree_predite)

    if d_min <= duree_predite <= d_max:
        score += 30
    elif duree_predite < d_min * 0.8:
        score += 16
        facteurs.append(
            f"Durée prédite ({duree_predite:.0f}j) très courte "
            f"pour un {type_projet} (benchmark : {d_min}–{d_max}j)"
        )
        recs.append("Durée optimiste : vérifier que le périmètre est réaliste.")
    elif duree_predite <= d_max * 1.3:
        score += 22
        facteurs.append(f"Durée légèrement au-dessus du benchmark {type_projet}")
    else:
        score += 7
        facteurs.append(
            f"Durée ({duree_predite:.0f}j) largement supérieure "
            f"au benchmark {type_projet} (max {d_max}j)"
        )
        recs.append(
            "Durée très longue : envisager un découpage en sous-projets "
            "ou une réduction du périmètre initial."
        )

    # ── 3. Cohérence budget_initial / cout_predit (max 20 pts) ─────────────
    if budget_initial > 0 and cout_predit > 0:
        ratio = cout_predit / budget_initial
        details["ratio_cout_budget"] = round(ratio, 2)
        if 0.85 <= ratio <= 1.10:
            score += 20
        elif 0.70 <= ratio <= 1.25:
            score += 14
        elif 0.50 <= ratio <= 1.50:
            score += 8
            facteurs.append("Écart notable entre budget annoncé et coût prédit")
            recs.append("Recalibrer le budget avec le client avant contractualisation.")
        else:
            score += 2
            facteurs.append(
                f"Écart majeur budget/coût (ratio {ratio:.2f}) — budget mal estimé"
            )
            recs.append("Révision du budget obligatoire avant démarrage.")

    # ── 4. Bonus complexité/valeur (max 15 pts) ────────────────────────────
    # Un projet complexe avec beaucoup d'utilisateurs a un ROI plus justifiable
    if nb_utilisateurs >= 500 and complexite >= 3:
        score += 15
    elif nb_utilisateurs >= 200 and complexite >= 2:
        score += 10
    elif nb_utilisateurs >= 50:
        score += 5

    score = max(0, min(100, score))

    if score >= 75:
        niveau, hex_c = "Très viable", "#16a34a"
    elif score >= 55:
        niveau, hex_c = "Viable",      "#65a30d"
    elif score >= 35:
        niveau, hex_c = "Incertaine",  "#ea580c"
    else:
        niveau, hex_c = "Risquée",     "#dc2626"

    if not recs:
        recs.append("Viabilité économique solide. Le business case est défendable.")

    return ViabilityResult(
        score=score,
        niveau=niveau,
        couleur_hex=hex_c,
        facteurs=facteurs,
        recommandations=recs,
        details=details,
    )
