"""
risk_scorer.py — ProPrism
=========================
Score de risque projet : ce qui peut mal tourner.

Interface publique :
    compute_risk(features, predictions, context=None) -> RiskResult

    features    : dict avec les 12 clés de FEATURE_ORDER (config.py)
    predictions : dict avec clés 'duree_jours' et 'cout_mad' (sortie de predictor.predict())
    context     : SprintContext optionnel — None en V académique

Bases théoriques :
    - Standish Group CHAOS Reports (facteurs de dépassement)
    - Loi de Brooks — The Mythical Man-Month (1975)
    - Pondérations calibrées sur la littérature de gestion de projet IT
"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


# ── Types de projets et secteurs valides (alignés avec config.py) ───────────
TYPES_PROJETS_VALIDES = {"Data/BI", "DevOps/Infra", "ERP", "Mobile", "Web"}
SECTEURS_VALIDES = {"Commerce", "Education", "Finance", "Immobilier",
                    "Industrie", "Public", "Sante", "Tech"}


@dataclass
class SprintContext:
    """
    Données live de pilotage — active le sous-scorer de dérive temporelle.
    Non utilisé en V académique (context=None).
    """
    sprint_courant: int
    avancement_reel: float       # 0.0 → 1.0
    avancement_predit: float     # 0.0 → 1.0
    budget_consomme: float       # MAD dépensés à ce jour
    nb_tickets_ouverts: int = 0
    nb_tickets_fermes: int = 0
    nb_incidents_bloquants: int = 0


@dataclass
class RiskResult:
    score: int           # 0–100
    niveau: str          # Faible / Modéré / Élevé / Critique
    couleur_hex: str
    facteurs: list[str] = field(default_factory=list)
    recommandations: list[str] = field(default_factory=list)
    sous_scores: dict = field(default_factory=dict)
    context_mode: str = "static"


# ── Sous-scoreurs ────────────────────────────────────────────────────────────

def _score_complexite(features: dict, max_pts: int) -> tuple[int, list[str]]:
    """Complexité structurelle — complexite, modules, intégrations."""
    score = 0
    facteurs = []

    complexite = int(features.get("complexite", 3))
    score += round((complexite / 5) * (max_pts * 0.55))
    if complexite >= 4:
        facteurs.append(f"Complexité technique élevée (niveau {complexite}/5)")

    nb_modules = int(features.get("nb_modules", 8))
    if nb_modules >= 15:
        score += round(max_pts * 0.25)
        facteurs.append(f"Périmètre très large ({nb_modules} modules)")
    elif nb_modules >= 10:
        score += round(max_pts * 0.15)
    else:
        score += round(max_pts * 0.05)

    if features.get("integration_externe", 0):
        score += round(max_pts * 0.12)
        facteurs.append("Intégrations avec systèmes externes")

    if features.get("migration_donnees", 0):
        score += round(max_pts * 0.08)
        facteurs.append("Migration / reprise de données")

    return min(score, max_pts), facteurs


def _score_tension_equipe(features: dict, max_pts: int) -> tuple[int, list[str]]:
    """Tension équipe/périmètre — Loi de Brooks."""
    score = 0
    facteurs = []

    nb_modules    = int(features.get("nb_modules", 8))
    taille_equipe = max(int(features.get("taille_equipe", 6)), 1)
    experience    = int(features.get("experience_chef", 5))

    ratio = nb_modules / taille_equipe
    if ratio > 4.0:
        score += round(max_pts * 0.60)
        facteurs.append(f"Sous-effectif critique : ratio {ratio:.1f} modules/pers.")
    elif ratio > 2.5:
        score += round(max_pts * 0.35)
        facteurs.append(f"Charge élevée par membre (ratio {ratio:.1f})")
    elif ratio > 1.8:
        score += round(max_pts * 0.15)
    else:
        score += round(max_pts * 0.05)

    if experience < 3:
        score += round(max_pts * 0.35)
        facteurs.append(f"Chef de projet peu expérimenté ({experience} an(s))")
    elif experience < 5:
        score += round(max_pts * 0.20)
        facteurs.append(f"Expérience chef de projet limitée ({experience} ans)")
    elif experience >= 10:
        pass  # facteur atténuant
    else:
        score += round(max_pts * 0.08)

    if taille_equipe <= 2:
        score += round(max_pts * 0.10)
        facteurs.append("Équipe très réduite — risque de bus factor")

    return min(score, max_pts), facteurs


def _score_budget(features: dict, predictions: dict, max_pts: int) -> tuple[int, list[str]]:
    """Pression budgétaire — ratio coût prédit / budget initial."""
    budget = float(features.get("budget_initial", 500_000))
    cout   = float(predictions.get("cout_mad", 0))  # clé réelle de predictor.py
    facteurs = []

    if budget <= 0 or cout <= 0:
        return 0, ["Budget ou coût prédit non disponible"]

    ratio = cout / budget
    depassement = cout - budget

    if ratio > 1.30:
        score = max_pts
        facteurs.append(
            f"Dépassement budgétaire critique prédit : +{(ratio-1)*100:.0f}% "
            f"(+{depassement:,.0f} MAD)"
        )
    elif ratio > 1.15:
        score = round(max_pts * 0.70)
        facteurs.append(f"Dépassement budgétaire prédit : +{(ratio-1)*100:.0f}%")
    elif ratio > 1.05:
        score = round(max_pts * 0.40)
        facteurs.append("Coût prédit proche du plafond budgétaire")
    elif ratio < 0.80:
        score = round(max_pts * 0.15)
        facteurs.append("Budget très supérieur au coût prédit — vérifier le périmètre")
    else:
        score = round(max_pts * 0.10)

    complexite = int(features.get("complexite", 3))
    if budget < 100_000 and complexite >= 4:
        score = min(score + round(max_pts * 0.15), max_pts)
        facteurs.append("Budget très serré pour un projet de haute complexité")

    return min(score, max_pts), facteurs


def _score_derive(context: Optional[SprintContext], max_pts: int) -> tuple[int, list[str], bool]:
    """Dérive temporelle live — désactivé si context=None."""
    if context is None:
        return 0, [], False  # (score, facteurs, actif)

    score = 0
    facteurs = []
    ecart = context.avancement_predit - context.avancement_reel

    if ecart > 0.25:
        score += round(max_pts * 0.55)
        facteurs.append(
            f"Retard critique : {context.avancement_reel*100:.0f}% réel "
            f"vs {context.avancement_predit*100:.0f}% attendu"
        )
    elif ecart > 0.10:
        score += round(max_pts * 0.30)
        facteurs.append(f"Retard modéré ({ecart*100:.0f}% d'écart)")

    total = context.nb_tickets_ouverts + context.nb_tickets_fermes
    if total > 0 and context.nb_tickets_ouverts / total > 0.65:
        score += round(max_pts * 0.25)
        facteurs.append(f"{context.nb_tickets_ouverts}/{total} tickets encore ouverts")

    if context.nb_incidents_bloquants > 0:
        score += round(max_pts * 0.20)
        facteurs.append(f"{context.nb_incidents_bloquants} incident(s) bloquant(s)")

    return min(score, max_pts), facteurs, True


# ── Catégorisation ───────────────────────────────────────────────────────────

def _categoriser(score: int) -> tuple[str, str]:
    if score < 25:
        return "Faible", "#16a34a"
    elif score < 50:
        return "Modéré", "#ea580c"
    elif score < 75:
        return "Élevé", "#dc2626"
    else:
        return "Critique", "#991b1b"


def _recommandations(features: dict, niveau: str,
                     s_equipe: int, max_equipe: int,
                     s_budget: int, max_budget: int,
                     s_complexite: int, max_complexite: int) -> list[str]:
    recs = []
    ratio = int(features.get("nb_modules", 8)) / max(int(features.get("taille_equipe", 6)), 1)

    if s_equipe >= max_equipe * 0.5 and ratio > 3:
        recs.append(
            f"Renforcer l'équipe ou réduire le périmètre "
            f"(ratio actuel {ratio:.1f} modules/pers., seuil critique : 3.0)."
        )
    if int(features.get("experience_chef", 5)) < 5:
        recs.append("Associer un référent senior au chef de projet dès le sprint 1.")
    if s_budget >= max_budget * 0.4:
        recs.append(
            "Réviser le budget avec le client : le coût prédit dépasse l'enveloppe. "
            "Envisager un découpage en phases."
        )
    if s_complexite >= max_complexite * 0.6:
        if features.get("integration_externe", 0) and features.get("migration_donnees", 0):
            recs.append("Intégration + migration simultanées : prévoir un sprint de cadrage technique dédié.")
        if int(features.get("complexite", 3)) >= 4:
            recs.append("Complexité élevée : adopter une approche itérative avec livrables intermédiaires validés.")

    if not recs:
        recs.append("Profil de risque acceptable. Maintenir un suivi régulier des KPIs projet.")
    return recs


# ── Point d'entrée public ────────────────────────────────────────────────────

def compute_risk(
    features: dict,
    predictions: dict,
    context: Optional[SprintContext] = None,
) -> RiskResult:
    """
    Calcule le score de risque global (0–100).

    features    : 12 features du projet (noms exacts de config.FEATURE_ORDER)
    predictions : sortie de predictor.predict() — clés 'duree_jours' et 'cout_mad'
    context     : SprintContext optionnel (None en V académique)
    """
    W = {"complexite": 35, "equipe": 30, "budget": 25, "derive": 10}

    s_cx, f_cx = _score_complexite(features, W["complexite"])
    s_eq, f_eq = _score_tension_equipe(features, W["equipe"])
    s_bg, f_bg = _score_budget(features, predictions, W["budget"])
    s_dv, f_dv, derive_actif = _score_derive(context, W["derive"])

    max_possible = W["complexite"] + W["equipe"] + W["budget"]
    if derive_actif:
        max_possible += W["derive"]

    score_brut = s_cx + s_eq + s_bg + (s_dv if derive_actif else 0)
    score_final = max(0, min(100, round(score_brut / max_possible * 100)))

    niveau, hex_c = _categoriser(score_final)
    tous_facteurs = f_cx + f_eq + f_bg + (f_dv if derive_actif else [])
    recs = _recommandations(features, niveau, s_eq, W["equipe"],
                            s_bg, W["budget"], s_cx, W["complexite"])

    return RiskResult(
        score=score_final,
        niveau=niveau,
        couleur_hex=hex_c,
        facteurs=tous_facteurs,
        recommandations=recs,
        sous_scores={
            "Complexité structurelle": {"score": s_cx, "max": W["complexite"]},
            "Tension équipe/périmètre": {"score": s_eq, "max": W["equipe"]},
            "Pression budgétaire":  {"score": s_bg, "max": W["budget"]},
            "Dérive temporelle":    {"score": s_dv, "max": W["derive"], "actif": derive_actif},
        },
        context_mode="live" if derive_actif else "static",
    )
