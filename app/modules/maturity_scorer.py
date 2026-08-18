"""
maturity_scorer.py — ProPrism
==============================
Score de maturité : qualité de définition du projet au lancement.

Un projet complexe peut être mature (bien défini).
Un projet simple peut être immature (périmètre flou).

Bases théoriques :
    - Boehm & Turner — Balancing Agility and Discipline (2004)
      → adéquation méthodologie / type de projet
    - Cadence Scrum : ~1 livrable / 10 jours ouvrables = rythme sain
    - Benchmark MAD : coût journalier développeur Maroc 300–800 MAD/j (charges incluses)

    predictions : dict avec clés 'duree_jours' et 'cout_mad' (sortie predictor.predict())
"""

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class MaturityResult:
    score: int          # 0–100 (100 = très mature)
    niveau: str         # Faible / Acceptable / Bonne / Excellente
    couleur_hex: str
    facteurs: list[str] = field(default_factory=list)
    recommandations: list[str] = field(default_factory=list)


# Adéquation méthodologie/type projet — score sur 25
# Source : Boehm & Turner (2004) + pratiques industrie IT
_METHODO_SCORE: dict[tuple[str, str], int] = {
    # ERP : cycles longs, dépendances inter-modules → Waterfall/Hybride préféré
    ("ERP",         "Waterfall"): 23,
    ("ERP",         "Hybride"):   21,
    ("ERP",         "Agile"):     13,
    # Web : cycles courts, feedback rapide → Agile optimal
    ("Web",         "Agile"):     24,
    ("Web",         "Hybride"):   20,
    ("Web",         "Waterfall"): 11,
    # Mobile : itérations rapides, store releases → Agile optimal
    ("Mobile",      "Agile"):     24,
    ("Mobile",      "Hybride"):   18,
    ("Mobile",      "Waterfall"): 10,
    # Data/BI : exploration itérative → Agile/Hybride
    ("Data/BI",     "Agile"):     22,
    ("Data/BI",     "Hybride"):   23,
    ("Data/BI",     "Waterfall"): 14,
    # DevOps/Infra : automatisation continue → Agile/Hybride
    ("DevOps/Infra","Agile"):     23,
    ("DevOps/Infra","Hybride"):   22,
    ("DevOps/Infra","Waterfall"): 12,
}


def compute_maturity(features: dict, predictions: dict) -> MaturityResult:
    """
    Calcule le score de maturité projet (0–100).
    Plus le score est élevé, mieux le projet est défini.
    """
    score = 0
    facteurs = []
    recs = []

    type_projet   = features.get("type_projet", "Web")
    methodologie  = features.get("methodologie", "Agile")
    nb_modules    = int(features.get("nb_modules", 8))
    nb_livrables  = int(features.get("nb_livrables", 12))
    taille_equipe = max(int(features.get("taille_equipe", 6)), 1)
    duree_predite = float(predictions.get("duree_jours", 90))  # clé réelle
    cout_predit   = float(predictions.get("cout_mad", 300_000))  # clé réelle

    # ── 1. Adéquation méthodologie / type projet (max 25 pts) ──────────────
    pts_methodo = _METHODO_SCORE.get((type_projet, methodologie), 15)
    score += pts_methodo
    if pts_methodo < 15:
        facteurs.append(
            f"Méthodologie {methodologie} peu adaptée à un projet {type_projet}"
        )
        if type_projet == "ERP":
            recs.append("Pour un ERP, préférer Waterfall ou Hybride (cycles longs, dépendances fortes).")
        else:
            recs.append(f"Pour un {type_projet}, Agile ou Hybride est généralement plus adapté.")

    # ── 2. Cohérence nb_livrables / durée prédite (max 25 pts) ────────────
    # Cadence saine Scrum : ~1 livrable toutes les 10 jours ouvrables
    if duree_predite > 0:
        ratio_ideal = duree_predite / 10
        ecart = abs(nb_livrables - ratio_ideal) / max(ratio_ideal, 1)

        if ecart < 0.30:
            score += 25
        elif ecart < 0.60:
            score += 18
            facteurs.append("Rythme de livrables légèrement décalé par rapport à la durée prédite")
        elif ecart < 1.00:
            score += 10
            facteurs.append(
                f"Décalage livraisons/durée : {nb_livrables} livrables "
                f"pour {duree_predite:.0f} jours (idéal ≈ {ratio_ideal:.0f})"
            )
            recs.append("Revoir le découpage en livrables pour mieux cadencer le projet.")
        else:
            score += 3
            facteurs.append(
                f"Forte incohérence : {nb_livrables} livrables pour {duree_predite:.0f}j"
            )
            recs.append("Réviser entièrement le plan de livraison.")

    # ── 3. Cohérence coût/équipe/durée — coût journalier par personne (max 25 pts)
    # Benchmark MAD : développeur Maroc ≈ 300–800 MAD/j (charges incluses)
    if taille_equipe > 0 and duree_predite > 0:
        cout_jr_pers = cout_predit / (taille_equipe * duree_predite)
        if 300 <= cout_jr_pers <= 900:
            score += 25
        elif 200 <= cout_jr_pers <= 1_400:
            score += 18
            facteurs.append(
                f"Coût journalier/pers. légèrement hors norme ({cout_jr_pers:.0f} MAD)"
            )
        elif 100 <= cout_jr_pers <= 2_000:
            score += 10
            facteurs.append(
                f"Coût journalier/pers. atypique ({cout_jr_pers:.0f} MAD — norme : 300–900 MAD)"
            )
            recs.append("Vérifier la cohérence entre l'équipe, la durée et le budget.")
        else:
            score += 2
            facteurs.append(
                f"Incohérence budget/équipe/durée (coût/j/pers = {cout_jr_pers:.0f} MAD)"
            )
            recs.append("Réviser au moins un des trois paramètres : équipe, durée ou budget.")

    # ── 4. Clarté périmètre : ratio modules/livrables (max 25 pts) ─────────
    # Un périmètre bien défini a ~1–2 modules par livrable
    if nb_livrables > 0:
        ratio_ml = nb_modules / nb_livrables
        if 0.5 <= ratio_ml <= 2.0:
            score += 25
        elif 0.3 <= ratio_ml <= 3.0:
            score += 18
        elif 0.2 <= ratio_ml <= 4.0:
            score += 10
            facteurs.append(
                f"Ratio modules/livrables déséquilibré ({ratio_ml:.1f}) — périmètre potentiellement flou"
            )
            recs.append("Affiner le découpage fonctionnel entre modules et livrables.")
        else:
            score += 3
            facteurs.append(
                f"Ratio modules/livrables très déséquilibré ({ratio_ml:.1f}) — redéfinir le périmètre"
            )
            recs.append("Réviser la définition du périmètre et le découpage en livrables.")

    score = max(0, min(100, score))

    if score >= 75:
        niveau, hex_c = "Excellente", "#16a34a"
    elif score >= 50:
        niveau, hex_c = "Bonne",      "#65a30d"
    elif score >= 30:
        niveau, hex_c = "Acceptable", "#ea580c"
    else:
        niveau, hex_c = "Faible",     "#dc2626"
        if not recs:
            recs.append(
                "Maturité faible : organiser un atelier de cadrage "
                "avant tout démarrage de développement."
            )

    if not recs:
        recs.append("Bonne maturité projet. Maintenir la rigueur de définition tout au long des sprints.")

    return MaturityResult(
        score=score,
        niveau=niveau,
        couleur_hex=hex_c,
        facteurs=facteurs,
        recommandations=recs,
    )
