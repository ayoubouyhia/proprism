"""
dashboard.py — ProPrism
========================
Composant Streamlit qui affiche le dashboard des 4 scores analytiques.

Usage dans streamlit_app.py — ajouter APRÈS le bloc `else` des résultats :

    from modules.dashboard import render_dashboard
    ...
    # Dans le bloc else (après les deux st.plotly_chart) :
    render_dashboard(features_saisies, res)

Paramètres attendus :
    features_saisies : dict des 12 features (déjà construit dans streamlit_app.py)
    res              : dict retourné par predictor.predict()
                       → clés : duree_jours, cout_mad,
                                feature_importances_duree, feature_importances_cout
"""

from __future__ import annotations
import math
import streamlit as st

from modules.risk_scorer          import compute_risk
from modules.maturity_scorer      import compute_maturity
from modules.viability_scorer     import compute_viability
from modules.org_complexity_scorer import compute_org_complexity


# ── CSS injecté une seule fois ───────────────────────────────────────────────
_CSS = """
<style>
/* Carte de score */
.pp-card {
    border-radius: 14px;
    padding: 16px 12px 12px;
    text-align: center;
    border: 1px solid #e5e7eb;
    background: #ffffff;
    box-shadow: 0 1px 6px rgba(0,0,0,0.07);
}
.pp-card-label {
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: #6b7280;
    margin-bottom: 4px;
}
.pp-card-num {
    font-size: 2.2rem;
    font-weight: 800;
    letter-spacing: -1.5px;
    line-height: 1;
    margin-top: 2px;
}
.pp-card-niveau {
    font-size: 0.72rem;
    font-weight: 600;
    margin-top: 5px;
    padding: 2px 10px;
    border-radius: 20px;
    display: inline-block;
}
/* Barres de sous-scores */
.pp-bar-wrap { margin: 6px 0; }
.pp-bar-head {
    display: flex;
    justify-content: space-between;
    font-size: 0.74rem;
    color: #4b5563;
    margin-bottom: 3px;
}
.pp-bar-bg {
    height: 5px;
    border-radius: 3px;
    background: #e5e7eb;
}
.pp-bar-fill {
    height: 100%;
    border-radius: 3px;
}
/* Items facteurs / recommandations */
.pp-fact {
    font-size: 0.80rem;
    padding: 6px 10px;
    border-radius: 6px;
    background: #fef2f2;
    border-left: 3px solid #ef4444;
    margin-bottom: 5px;
    line-height: 1.45;
    color: #374151;
}
.pp-rec {
    font-size: 0.80rem;
    padding: 6px 10px;
    border-radius: 6px;
    background: #eff6ff;
    border-left: 3px solid #3b82f6;
    margin-bottom: 5px;
    line-height: 1.45;
    color: #374151;
}
.pp-ok {
    font-size: 0.80rem;
    padding: 6px 10px;
    border-radius: 6px;
    background: #f0fdf4;
    border-left: 3px solid #22c55e;
    margin-bottom: 5px;
    color: #374151;
}
.pp-section {
    font-size: 0.68rem;
    font-weight: 700;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: #9ca3af;
    margin: 12px 0 6px;
}
</style>
"""


def _gauge_svg(score: int, hex_color: str, size: int = 110) -> str:
    """Demi-jauge SVG animée (0–100 → arc 0°–180°)."""
    r  = size * 0.39
    cx = size / 2
    cy = size * 0.52
    angle = (score / 100) * 180
    rad   = math.radians(angle)
    x_end = cx - r * math.cos(rad)
    y_end = cy - r * math.sin(rad)
    large = 1 if angle > 180 else 0
    perim = math.pi * r
    arc   = int(angle / 180 * perim)

    bg_d  = f"M {cx-r:.1f} {cy:.1f} A {r:.1f} {r:.1f} 0 0 1 {cx+r:.1f} {cy:.1f}"
    val_d = f"M {cx-r:.1f} {cy:.1f} A {r:.1f} {r:.1f} 0 {large} 1 {x_end:.2f} {y_end:.2f}"

    return (
        f'<svg width="{size}" height="{int(size*0.58)}" '
        f'viewBox="0 0 {size} {int(size*0.58)}">'
        f'<path d="{bg_d}" fill="none" stroke="#e5e7eb" stroke-width="8" stroke-linecap="round"/>'
        f'<path d="{val_d}" fill="none" stroke="{hex_color}" stroke-width="8" stroke-linecap="round">'
        f'<animate attributeName="stroke-dasharray" from="0 400" to="{arc} 400" dur="0.8s" fill="freeze"/>'
        f"</path></svg>"
    )


def _bar_color(ratio: float) -> str:
    if ratio < 0.35:
        return "#22c55e"
    elif ratio < 0.60:
        return "#f59e0b"
    elif ratio < 0.80:
        return "#ef4444"
    else:
        return "#991b1b"


def _card_html(label: str, score: int, niveau: str, hex_color: str) -> str:
    bg_tint = hex_color + "1a"
    return (
        f'<div class="pp-card">'
        f'<div class="pp-card-label">{label}</div>'
        f"{_gauge_svg(score, hex_color)}"
        f'<div class="pp-card-num" style="color:{hex_color}">{score}</div>'
        f'<div class="pp-card-niveau" style="background:{bg_tint};color:{hex_color};">{niveau}</div>'
        f"</div>"
    )


def render_dashboard(features_saisies: dict, res: dict, context=None) -> None:
    """
    Affiche le dashboard des 4 scores analytiques.

    Paramètres
    ----------
    features_saisies : dict des 12 features (construit dans streamlit_app.py ligne ~220)
    res              : dict retourné par predictor.predict()
                       → contient 'duree_jours', 'cout_mad', ...
    context          : SprintContext optionnel — None en V académique
    """
    # Injection CSS (idempotent)
    st.markdown(_CSS, unsafe_allow_html=True)
    st.divider()
    st.subheader("📊 Dashboard d'analyse projet")

    # ── Calcul des 4 scores ─────────────────────────────────────────────────
    # 'res' contient déjà duree_jours et cout_mad — on le passe directement
    r_risk = compute_risk(features_saisies, res, context=context)
    r_mat  = compute_maturity(features_saisies, res)
    r_via  = compute_viability(features_saisies, res)
    r_org  = compute_org_complexity(features_saisies, res)

    # ── 4 cartes ────────────────────────────────────────────────────────────
    c1, c2, c3, c4 = st.columns(4, gap="small")
    with c1:
        st.markdown(_card_html("① Risque", r_risk.score, r_risk.niveau, r_risk.couleur_hex),
                    unsafe_allow_html=True)
    with c2:
        st.markdown(_card_html("② Maturité", r_mat.score, r_mat.niveau, r_mat.couleur_hex),
                    unsafe_allow_html=True)
    with c3:
        st.markdown(_card_html("③ Viabilité éco.", r_via.score, r_via.niveau, r_via.couleur_hex),
                    unsafe_allow_html=True)
    with c4:
        st.markdown(_card_html("④ Complexité org.", r_org.score, r_org.niveau, r_org.couleur_hex),
                    unsafe_allow_html=True)

    st.caption(
        "① Risque : ce qui peut mal tourner  ·  "
        "② Maturité : qualité de définition du projet  ·  "
        "③ Viabilité : business case économique  ·  "
        "④ Complexité org. : facteur humain et coordination"
    )

    # ── Détails dans des expanders ──────────────────────────────────────────
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    # Sous-scores du risque (le seul qui en a plusieurs)
    scores_data = [
        (
            "① Risque détaillé",
            r_risk.facteurs,
            r_risk.recommandations,
            r_risk.sous_scores,   # dict spécifique au risk_scorer
        ),
        ("② Maturité projet",            r_mat.facteurs, r_mat.recommandations, None),
        ("③ Viabilité économique",        r_via.facteurs, r_via.recommandations, None),
        ("④ Complexité organisationnelle",r_org.facteurs, r_org.recommandations, None),
    ]

    for titre, facteurs, recs, sous_scores in scores_data:
        with st.expander(titre, expanded=False):

            # Barres de sous-scores (risque uniquement)
            if sous_scores:
                st.markdown('<div class="pp-section">Décomposition</div>',
                            unsafe_allow_html=True)
                for nom, ss in sous_scores.items():
                    actif = ss.get("actif", True)
                    if not actif:
                        st.markdown(
                            f'<div style="font-size:0.75rem;color:#9ca3af;font-style:italic;">'
                            f'⬜ {nom} — non activé (données live requises)</div>',
                            unsafe_allow_html=True,
                        )
                        continue
                    ratio = ss["score"] / ss["max"] if ss["max"] > 0 else 0
                    bar_w = int(ratio * 100)
                    bar_c = _bar_color(ratio)
                    st.markdown(
                        f'<div class="pp-bar-wrap">'
                        f'<div class="pp-bar-head">'
                        f'<span>{nom}</span>'
                        f'<span style="color:#9ca3af">{ss["score"]}/{ss["max"]} pts</span>'
                        f"</div>"
                        f'<div class="pp-bar-bg">'
                        f'<div class="pp-bar-fill" style="width:{bar_w}%;background:{bar_c};"></div>'
                        f"</div></div>",
                        unsafe_allow_html=True,
                    )

            # Facteurs
            if facteurs:
                st.markdown('<div class="pp-section">Points d\'attention</div>',
                            unsafe_allow_html=True)
                for f in facteurs:
                    st.markdown(f'<div class="pp-fact">⚠️ {f}</div>',
                                unsafe_allow_html=True)
            else:
                st.markdown(
                    '<div class="pp-ok">✅ Aucun point d\'attention identifié.</div>',
                    unsafe_allow_html=True,
                )

            # Recommandations
            st.markdown('<div class="pp-section">Recommandations</div>',
                        unsafe_allow_html=True)
            for r in recs:
                st.markdown(f'<div class="pp-rec">💡 {r}</div>',
                            unsafe_allow_html=True)
