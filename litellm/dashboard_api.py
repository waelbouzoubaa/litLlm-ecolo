"""
API Dashboard - Endpoints FastAPI pour exploiter les vues PostgreSQL
"""

import os
from typing import Optional
from datetime import date
import psycopg2
from psycopg2.extras import RealDictCursor
from fastapi import APIRouter, Query, HTTPException

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

def get_db_connection():
    """Crée une connexion à la base de données."""
    raw_url = os.environ.get("DATABASE_URL", "")
    db_url = raw_url.split("?")[0].strip()
    if not db_url:
        raise HTTPException(status_code=500, detail="DATABASE_URL non configurée")
    return psycopg2.connect(db_url, cursor_factory=RealDictCursor)


# ============================================================
# 1. LISTE DES REQUÊTES (dashboard_logs)
# ============================================================
@router.get("/logs")
def get_logs(
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    utilisateur: Optional[str] = Query(default=None),
    modele: Optional[str] = Query(default=None),
    date_debut: Optional[date] = Query(default=None),
    date_fin: Optional[date] = Query(default=None),
):
    """
    Récupère la liste des requêtes avec filtres optionnels.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        # Construction de la requête avec filtres
        query = "SELECT * FROM dashboard_logs WHERE 1=1"
        params = []
        
        if utilisateur:
            query += " AND utilisateur = %s"
            params.append(utilisateur)
        
        if modele:
            query += " AND modele ILIKE %s"
            params.append(f"%{modele}%")
        
        if date_debut:
            query += " AND timestamp >= %s"
            params.append(date_debut)
        
        if date_fin:
            query += " AND timestamp <= %s"
            params.append(date_fin)
        
        query += " ORDER BY timestamp DESC LIMIT %s OFFSET %s"
        params.extend([limit, offset])
        
        cur.execute(query, params)
        rows = cur.fetchall()
        
        cur.close()
        conn.close()
        
        return {
            "count": len(rows),
            "limit": limit,
            "offset": offset,
            "data": rows
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 2. RÉSUMÉ GLOBAL (dashboard_resume)
# ============================================================
@router.get("/resume")
def get_resume():
    """
    Récupère les statistiques globales.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("SELECT * FROM dashboard_resume")
        row = cur.fetchone()
        
        cur.close()
        conn.close()
        
        return row or {}
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 3. STATS PAR MODÈLE (dashboard_stats_modele)
# ============================================================
@router.get("/stats/modeles")
def get_stats_modeles():
    """
    Récupère les statistiques agrégées par modèle.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("SELECT * FROM dashboard_stats_modele")
        rows = cur.fetchall()
        
        cur.close()
        conn.close()
        
        return {
            "count": len(rows),
            "data": rows
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 4. STATS PAR UTILISATEUR (dashboard_stats_utilisateur)
# ============================================================
@router.get("/stats/utilisateurs")
def get_stats_utilisateurs():
    """
    Récupère les statistiques agrégées par utilisateur.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("SELECT * FROM dashboard_stats_utilisateur")
        rows = cur.fetchall()
        
        cur.close()
        conn.close()
        
        return {
            "count": len(rows),
            "data": rows
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 5. STATS PAR JOUR (dashboard_stats_jour)
# ============================================================
@router.get("/stats/jours")
def get_stats_jours(
    limit: int = Query(default=30, ge=1, le=365),
    date_debut: Optional[date] = Query(default=None),
    date_fin: Optional[date] = Query(default=None),
):
    """
    Récupère les statistiques agrégées par jour.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        query = "SELECT * FROM dashboard_stats_jour WHERE 1=1"
        params = []
        
        if date_debut:
            query += " AND jour >= %s"
            params.append(date_debut)
        
        if date_fin:
            query += " AND jour <= %s"
            params.append(date_fin)
        
        query += " ORDER BY jour DESC LIMIT %s"
        params.append(limit)
        
        cur.execute(query, params)
        rows = cur.fetchall()
        
        cur.close()
        conn.close()
        
        return {
            "count": len(rows),
            "data": rows
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 6. DÉTAIL D'UNE REQUÊTE
# ============================================================
@router.get("/logs/{request_id}")
def get_log_detail(request_id: str):
    """
    Récupère le détail d'une requête spécifique.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute(
            "SELECT * FROM dashboard_logs WHERE request_id = %s",
            (request_id,)
        )
        row = cur.fetchone()
        
        cur.close()
        conn.close()
        
        if not row:
            raise HTTPException(status_code=404, detail="Requête non trouvée")
        
        return row
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 7. IMPACT ENVIRONNEMENTAL TOTAL
# ============================================================
@router.get("/impact")
def get_impact_total(
    date_debut: Optional[date] = Query(default=None),
    date_fin: Optional[date] = Query(default=None),
):
    """
    Récupère l'impact environnemental total avec équivalences.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        query = """
            SELECT 
                COUNT(*) AS total_requetes,
                COALESCE(SUM(total_tokens), 0) AS tokens_total,
                
                -- CO2 (grammes)
                ROUND(COALESCE(SUM((gwp_min + gwp_max) / 2) * 1000, 0)::numeric, 4) AS co2_total_g,
                
                -- Énergie (Wh)
                ROUND(COALESCE(SUM((energy_min + energy_max) / 2) * 1000, 0)::numeric, 4) AS energie_total_wh,
                
                -- Eau (mL)
                ROUND(COALESCE(SUM((wcf_min + wcf_max) / 2) * 1000, 0)::numeric, 4) AS eau_total_ml
                
            FROM history_logs
            WHERE impacts IS NOT NULL
        """
        params = []
        
        if date_debut:
            query = query.replace("WHERE impacts IS NOT NULL", 
                                  "WHERE impacts IS NOT NULL AND timestamp >= %s")
            params.append(date_debut)
        
        if date_fin:
            if date_debut:
                query += " AND timestamp <= %s"
            else:
                query = query.replace("WHERE impacts IS NOT NULL", 
                                      "WHERE impacts IS NOT NULL AND timestamp <= %s")
            params.append(date_fin)
        
        cur.execute(query, params)
        row = cur.fetchone()
        
        cur.close()
        conn.close()
        
        # Calcul des équivalences
        co2_g = float(row['co2_total_g']) if row['co2_total_g'] else 0
        energie_wh = float(row['energie_total_wh']) if row['energie_total_wh'] else 0
        eau_ml = float(row['eau_total_ml']) if row['eau_total_ml'] else 0
        
        return {
            "total_requetes": row['total_requetes'],
            "tokens_total": row['tokens_total'],
            "co2": {
                "valeur": co2_g,
                "unite": "g",
                "equivalent_km_voiture": round(co2_g / 120, 4),  # ~120g CO2/km
                "equivalent_emails": round(co2_g / 4, 1),  # ~4g CO2/email
            },
            "energie": {
                "valeur": energie_wh,
                "unite": "Wh",
                "equivalent_charge_smartphone": round(energie_wh / 10, 2),  # ~10Wh/charge
            },
            "eau": {
                "valeur": eau_ml,
                "unite": "mL",
            }
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 8. TOP REQUÊTES (plus coûteuses)
# ============================================================
@router.get("/top/co2")
def get_top_co2(limit: int = Query(default=10, ge=1, le=100)):
    """
    Récupère les requêtes les plus coûteuses en CO2.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            SELECT 
                id, timestamp, utilisateur, modele, 
                prompt, total_tokens, co2_moy_mg, energie_moy_mwh
            FROM dashboard_logs
            WHERE co2_moy_mg IS NOT NULL
            ORDER BY co2_moy_mg DESC
            LIMIT %s
        """, (limit,))
        
        rows = cur.fetchall()
        
        cur.close()
        conn.close()
        
        return {
            "count": len(rows),
            "data": rows
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 9. LISTE DES MODÈLES DISPONIBLES
# ============================================================
@router.get("/modeles")
def get_modeles():
    """
    Récupère la liste des modèles utilisés.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            SELECT DISTINCT model 
            FROM history_logs 
            WHERE model IS NOT NULL
            ORDER BY model
        """)
        
        rows = cur.fetchall()
        
        cur.close()
        conn.close()
        
        return {
            "count": len(rows),
            "modeles": [row['model'] for row in rows]
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 10. LISTE DES UTILISATEURS
# ============================================================
@router.get("/utilisateurs")
def get_utilisateurs():
    """
    Récupère la liste des utilisateurs.
    """
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        
        cur.execute("""
            SELECT DISTINCT end_user_id 
            FROM history_logs 
            WHERE end_user_id IS NOT NULL
            ORDER BY end_user_id
        """)
        
        rows = cur.fetchall()
        
        cur.close()
        conn.close()
        
        return {
            "count": len(rows),
            "utilisateurs": [row['end_user_id'] for row in rows]
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
