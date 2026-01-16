"""
Middleware pour capturer les requêtes/réponses LiteLLM avec impacts EcoLogits.
Ce middleware fait l'INSERT complet (requête + réponse + impacts) en une seule opération.
"""

import json
import os
from datetime import datetime
import psycopg2
from psycopg2.extras import Json
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response


def _safe_get_value(impacts: dict, key: str, min_or_max: str) -> float:
    """Extrait une valeur min ou max d'un impact de manière sécurisée."""
    try:
        return float(impacts.get(key, {}).get("value", {}).get(min_or_max))
    except (TypeError, ValueError):
        return None


def _to_dict(obj):
    """Convertit un objet en dict sérialisable."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "model_dump"):
        try:
            return obj.model_dump()
        except:
            pass
    if hasattr(obj, "dict"):
        try:
            return obj.dict()
        except:
            pass
    return {"raw": str(obj)}


class EcoLogitsImpactsMiddleware(BaseHTTPMiddleware):
    """
    Middleware qui intercepte les réponses des endpoints de completion
    et insère directement en base avec les impacts EcoLogits.
    """

    def __init__(self, app):
        super().__init__(app)
        raw_url = os.environ.get("DATABASE_URL", "")
        self.db_url = raw_url.split("?")[0].strip()
        
        if not self.db_url:
            print("⚠️ [EcoLogits Middleware] DATABASE_URL non définie, middleware désactivé", flush=True)
            self.disabled = True
        else:
            self.disabled = False
            self._init_table()
            print("✅ [EcoLogits Middleware] Initialisé avec succès", flush=True)

    def _init_table(self):
        """Crée la table history_logs et les vues si elles n'existent pas."""
        try:
            conn = psycopg2.connect(self.db_url)
            cur = conn.cursor()
            
            # ============================================================
            # 1. TABLE PRINCIPALE
            # ============================================================
            cur.execute("""
                CREATE TABLE IF NOT EXISTS history_logs (
                    id SERIAL PRIMARY KEY,
                    user_id TEXT,
                    end_user_id TEXT,
                    request_id TEXT,
                    model TEXT,
                    prompt JSONB,
                    response_json JSONB,
                    impacts JSONB,
                    impacts_source TEXT,
                    start_time TIMESTAMP NULL,
                    end_time TIMESTAMP NULL,
                    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    
                    -- Colonnes extraites pour le dashboard
                    prompt_text TEXT,
                    response_text TEXT,
                    prompt_tokens INTEGER,
                    completion_tokens INTEGER,
                    total_tokens INTEGER,
                    
                    -- Métriques EcoLogits
                    energy_min DOUBLE PRECISION,
                    energy_max DOUBLE PRECISION,
                    gwp_min DOUBLE PRECISION,
                    gwp_max DOUBLE PRECISION,
                    adpe_min DOUBLE PRECISION,
                    adpe_max DOUBLE PRECISION,
                    pe_min DOUBLE PRECISION,
                    pe_max DOUBLE PRECISION,
                    wcf_min DOUBLE PRECISION,
                    wcf_max DOUBLE PRECISION
                );
                
                CREATE INDEX IF NOT EXISTS idx_history_logs_request_id ON history_logs(request_id);
                CREATE INDEX IF NOT EXISTS idx_history_logs_timestamp ON history_logs(timestamp DESC);
                CREATE INDEX IF NOT EXISTS idx_history_logs_model ON history_logs(model);
                CREATE INDEX IF NOT EXISTS idx_history_logs_user ON history_logs(end_user_id);
            """)
            
            # ============================================================
            # 2. VUE DASHBOARD : Données propres et lisibles
            # ============================================================
            cur.execute("""
                CREATE OR REPLACE VIEW dashboard_logs AS
                SELECT 
                    -- Identifiants
                    id,
                    request_id,
                    timestamp,
                    
                    -- Utilisateur & Modèle
                    end_user_id AS utilisateur,
                    model AS modele,
                    
                    -- Prompt & Réponse
                    prompt_text AS prompt,
                    response_text AS reponse,
                    
                    -- Tokens
                    prompt_tokens,
                    completion_tokens,
                    total_tokens,
                    
                    -- Durée (en secondes)
                    ROUND(EXTRACT(EPOCH FROM (end_time - start_time))::numeric, 2) AS duree_sec,
                    
                    -- Énergie (kWh → mWh)
                    ROUND((energy_min * 1000000)::numeric, 4) AS energie_min_mwh,
                    ROUND((energy_max * 1000000)::numeric, 4) AS energie_max_mwh,
                    ROUND(((energy_min + energy_max) / 2 * 1000000)::numeric, 4) AS energie_moy_mwh,
                    
                    -- CO2 (kgCO2eq → mgCO2eq)
                    ROUND((gwp_min * 1000000)::numeric, 4) AS co2_min_mg,
                    ROUND((gwp_max * 1000000)::numeric, 4) AS co2_max_mg,
                    ROUND(((gwp_min + gwp_max) / 2 * 1000000)::numeric, 4) AS co2_moy_mg,
                    
                    -- Eau (L → mL)
                    ROUND((wcf_min * 1000)::numeric, 4) AS eau_min_ml,
                    ROUND((wcf_max * 1000)::numeric, 4) AS eau_max_ml,
                    ROUND(((wcf_min + wcf_max) / 2 * 1000)::numeric, 4) AS eau_moy_ml,
                    
                    -- Énergie Primaire (MJ → mJ)
                    ROUND((pe_min * 1000)::numeric, 4) AS energie_primaire_min_mj,
                    ROUND((pe_max * 1000)::numeric, 4) AS energie_primaire_max_mj,
                    ROUND(((pe_min + pe_max) / 2 * 1000)::numeric, 4) AS energie_primaire_moy_mj,
                    
                    -- Ressources abiotiques (kgSbeq → µgSbeq)
                    ROUND((adpe_min * 1000000000)::numeric, 6) AS ressources_min_ug,
                    ROUND((adpe_max * 1000000000)::numeric, 6) AS ressources_max_ug,
                    ROUND(((adpe_min + adpe_max) / 2 * 1000000000)::numeric, 6) AS ressources_moy_ug,
                    
                    -- Flag
                    CASE WHEN impacts IS NOT NULL THEN true ELSE false END AS has_impacts

                FROM history_logs
                ORDER BY timestamp DESC;
            """)
            
            # ============================================================
            # 3. VUE RÉSUMÉ : Stats globales pour widgets
            # ============================================================
            cur.execute("""
                CREATE OR REPLACE VIEW dashboard_resume AS
                SELECT 
                    COUNT(*) AS total_requetes,
                    COUNT(DISTINCT end_user_id) AS utilisateurs_uniques,
                    COUNT(DISTINCT model) AS modeles_utilises,
                    
                    -- Tokens
                    COALESCE(SUM(total_tokens), 0) AS tokens_total,
                    ROUND(COALESCE(AVG(total_tokens), 0)::numeric, 0) AS tokens_moyen,
                    
                    -- CO2 total (en grammes)
                    ROUND(COALESCE(SUM((gwp_min + gwp_max) / 2) * 1000, 0)::numeric, 4) AS co2_total_g,
                    
                    -- Énergie totale (en Wh)
                    ROUND(COALESCE(SUM((energy_min + energy_max) / 2) * 1000, 0)::numeric, 4) AS energie_total_wh,
                    
                    -- Eau totale (en L)
                    ROUND(COALESCE(SUM((wcf_min + wcf_max) / 2), 0)::numeric, 6) AS eau_total_l,
                    
                    -- Période
                    MIN(timestamp) AS premiere_requete,
                    MAX(timestamp) AS derniere_requete

                FROM history_logs
                WHERE impacts IS NOT NULL;
            """)
            
            # ============================================================
            # 4. VUE STATS PAR MODÈLE
            # ============================================================
            cur.execute("""
                CREATE OR REPLACE VIEW dashboard_stats_modele AS
                SELECT 
                    model AS modele,
                    COUNT(*) AS nb_requetes,
                    
                    -- Tokens
                    SUM(total_tokens) AS tokens_total,
                    ROUND(AVG(total_tokens)::numeric, 0) AS tokens_moyen,
                    
                    -- CO2 moyen par requête (mg)
                    ROUND(AVG((gwp_min + gwp_max) / 2 * 1000000)::numeric, 4) AS co2_moy_mg,
                    
                    -- CO2 total (g)
                    ROUND(SUM((gwp_min + gwp_max) / 2 * 1000)::numeric, 4) AS co2_total_g,
                    
                    -- Énergie moyenne (mWh)
                    ROUND(AVG((energy_min + energy_max) / 2 * 1000000)::numeric, 4) AS energie_moy_mwh,
                    
                    -- Temps de réponse moyen
                    ROUND(AVG(EXTRACT(EPOCH FROM (end_time - start_time)))::numeric, 2) AS duree_moy_sec

                FROM history_logs
                WHERE impacts IS NOT NULL
                GROUP BY model
                ORDER BY nb_requetes DESC;
            """)
            
            # ============================================================
            # 5. VUE STATS PAR UTILISATEUR
            # ============================================================
            cur.execute("""
                CREATE OR REPLACE VIEW dashboard_stats_utilisateur AS
                SELECT 
                    end_user_id AS utilisateur,
                    COUNT(*) AS nb_requetes,
                    
                    -- Tokens
                    SUM(total_tokens) AS tokens_total,
                    
                    -- CO2 total (g)
                    ROUND(SUM((gwp_min + gwp_max) / 2 * 1000)::numeric, 4) AS co2_total_g,
                    
                    -- Énergie totale (Wh)
                    ROUND(SUM((energy_min + energy_max) / 2 * 1000)::numeric, 4) AS energie_total_wh,
                    
                    -- Eau totale (mL)
                    ROUND(SUM((wcf_min + wcf_max) / 2 * 1000)::numeric, 4) AS eau_total_ml,
                    
                    -- Dernière activité
                    MAX(timestamp) AS derniere_activite

                FROM history_logs
                WHERE impacts IS NOT NULL
                GROUP BY end_user_id
                ORDER BY nb_requetes DESC;
            """)
            
            # ============================================================
            # 6. VUE STATS PAR JOUR
            # ============================================================
            cur.execute("""
                CREATE OR REPLACE VIEW dashboard_stats_jour AS
                SELECT 
                    DATE(timestamp) AS jour,
                    COUNT(*) AS nb_requetes,
                    COUNT(DISTINCT end_user_id) AS utilisateurs_actifs,
                    
                    -- Tokens
                    SUM(total_tokens) AS tokens_total,
                    
                    -- CO2 total (g)
                    ROUND(SUM((gwp_min + gwp_max) / 2 * 1000)::numeric, 4) AS co2_total_g,
                    
                    -- Énergie totale (Wh)
                    ROUND(SUM((energy_min + energy_max) / 2 * 1000)::numeric, 4) AS energie_total_wh,
                    
                    -- Eau totale (mL)
                    ROUND(SUM((wcf_min + wcf_max) / 2 * 1000)::numeric, 4) AS eau_total_ml

                FROM history_logs
                WHERE impacts IS NOT NULL
                GROUP BY DATE(timestamp)
                ORDER BY jour DESC;
            """)
            
            conn.commit()
            cur.close()
            conn.close()
            print("✅ [EcoLogits Middleware] Table et vues créées", flush=True)
            
        except Exception as e:
            print(f"⚠️ [EcoLogits Middleware] Init error: {e}", flush=True)

    async def dispatch(self, request, call_next):
        path = request.url.path
        
        # Vérifier si c'est un endpoint de completion
        is_completion_endpoint = any(ep in path for ep in [
            "/chat/completions",
            "/completions", 
            "/v1/chat/completions",
            "/v1/completions"
        ])
        
        if not is_completion_endpoint or self.disabled:
            return await call_next(request)

        # Capturer le body de la requête
        request_body = None
        start_time = datetime.utcnow()
        
        try:
            body_bytes = await request.body()
            request_body = json.loads(body_bytes.decode("utf-8"))
        except:
            pass

        # Appeler le handler suivant (LiteLLM + EcoLogits)
        response = await call_next(request)
        end_time = datetime.utcnow()

        # Vérifier le content-type
        content_type = response.headers.get("content-type", "")
        if "application/json" not in content_type:
            return response

        # Lire le body de la réponse
        response_body_bytes = b""
        async for chunk in response.body_iterator:
            response_body_bytes += chunk

        # Traiter et sauvegarder
        try:
            response_data = json.loads(response_body_bytes.decode("utf-8"))
            
            # Vérifier si c'est une réponse valide (pas une erreur)
            if "error" not in response_data and response_data.get("id"):
                self._insert_full_log(request_body, response_data, start_time, end_time)

        except json.JSONDecodeError as e:
            print(f"⚠️ [EcoLogits Middleware] Erreur JSON: {e}", flush=True)
        except Exception as e:
            print(f"❌ [EcoLogits Middleware] Erreur: {e}", flush=True)

        # Recréer la réponse
        return Response(
            content=response_body_bytes,
            status_code=response.status_code,
            headers=dict(response.headers),
            media_type=response.media_type,
        )

    def _insert_full_log(self, request_body: dict, response_data: dict, start_time, end_time):
        """Insère une ligne complète avec requête, réponse et impacts."""
        try:
            # Extraire les données de la requête
            messages = request_body.get("messages", []) if request_body else []
            model = request_body.get("model", "unknown") if request_body else "unknown"
            user = request_body.get("user", "unknown") if request_body else "unknown"
            
            # Extraire le prompt texte
            prompt_text = None
            if messages:
                for msg in reversed(messages):
                    if isinstance(msg, dict) and msg.get("role") == "user":
                        prompt_text = msg.get("content", "")[:10000]
                        break
            
            # Extraire les données de la réponse
            request_id = response_data.get("id")
            response_model = response_data.get("model", model)
            
            # Extraire la réponse texte
            response_text = None
            choices = response_data.get("choices", [])
            if choices:
                message = choices[0].get("message", {})
                response_text = message.get("content", "")[:10000]
            
            # Extraire les tokens
            usage = response_data.get("usage", {})
            prompt_tokens = usage.get("prompt_tokens")
            completion_tokens = usage.get("completion_tokens")
            total_tokens = usage.get("total_tokens")
            
            # Extraire les impacts
            impacts = response_data.get("impacts")
            impacts_dict = _to_dict(impacts) if impacts else None
            
            # Extraire les métriques individuelles
            energy_min = energy_max = gwp_min = gwp_max = None
            adpe_min = adpe_max = pe_min = pe_max = wcf_min = wcf_max = None
            
            if impacts_dict:
                energy_min = _safe_get_value(impacts_dict, "energy", "min")
                energy_max = _safe_get_value(impacts_dict, "energy", "max")
                gwp_min = _safe_get_value(impacts_dict, "gwp", "min")
                gwp_max = _safe_get_value(impacts_dict, "gwp", "max")
                adpe_min = _safe_get_value(impacts_dict, "adpe", "min")
                adpe_max = _safe_get_value(impacts_dict, "adpe", "max")
                pe_min = _safe_get_value(impacts_dict, "pe", "min")
                pe_max = _safe_get_value(impacts_dict, "pe", "max")
                wcf_min = _safe_get_value(impacts_dict, "wcf", "min")
                wcf_max = _safe_get_value(impacts_dict, "wcf", "max")

            # Nettoyer response_data pour enlever impacts (déjà extrait)
            response_clean = {k: v for k, v in response_data.items() if k != "impacts"}

            # INSERT en base
            conn = psycopg2.connect(self.db_url)
            cur = conn.cursor()
            
            cur.execute(
                """
                INSERT INTO history_logs
                    (user_id, end_user_id, request_id, model, prompt, response_json,
                     impacts, impacts_source, start_time, end_time,
                     prompt_text, response_text, prompt_tokens, completion_tokens, total_tokens,
                     energy_min, energy_max, gwp_min, gwp_max,
                     adpe_min, adpe_max, pe_min, pe_max, wcf_min, wcf_max)
                VALUES
                    (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                     %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    "unknown",  # user_id (sera enrichi si metadata disponible)
                    user,       # end_user_id
                    request_id,
                    response_model,
                    Json(messages),
                    Json(response_clean),
                    Json(impacts_dict) if impacts_dict else None,
                    "ecologits_middleware" if impacts_dict else None,
                    start_time,
                    end_time,
                    prompt_text,
                    response_text,
                    prompt_tokens,
                    completion_tokens,
                    total_tokens,
                    energy_min, energy_max,
                    gwp_min, gwp_max,
                    adpe_min, adpe_max,
                    pe_min, pe_max,
                    wcf_min, wcf_max,
                )
            )
            
            conn.commit()
            cur.close()
            conn.close()

            impacts_status = "✅ avec impacts" if impacts_dict else "⚠️ sans impacts"
            print(f"✅ [EcoLogits Middleware] INSERT {impacts_status} [ReqID: {request_id}]", flush=True)

        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"❌ [EcoLogits Middleware] DB Error: {e}", flush=True)
