"""
Custom Logger pour LiteLLM - Sauvegarde l'historique en PostgreSQL.

Note: Les impacts EcoLogits sont gérés par le middleware (ecologits_middleware.py)
qui fait un UPDATE après que la réponse soit enrichie.
"""

import os
import json
import asyncio
import psycopg2
from psycopg2.extras import Json

# NOTE: EcoLogits est initialisé dans entrypoint.py AVANT ce module
import litellm
from litellm.integrations.custom_logger import CustomLogger


def _to_dict(obj):
    """Convertit proprement un objet en dict sérialisable."""
    if obj is None:
        return None
    if isinstance(obj, dict):
        return obj
    if isinstance(obj, str):
        try:
            return json.loads(obj)
        except:
            return {"raw": obj}

    # Pydantic v2
    if hasattr(obj, "model_dump"):
        try:
            return obj.model_dump()
        except:
            pass
    # Pydantic v1
    if hasattr(obj, "dict"):
        try:
            return obj.dict()
        except:
            pass
    # Classique
    if hasattr(obj, "__dict__"):
        try:
            return dict(obj.__dict__)
        except:
            pass

    return {"raw": str(obj)}


class PostgresLogger(CustomLogger):
    """
    Logger custom qui insère chaque requête/réponse en base PostgreSQL.
    Les impacts EcoLogits seront ajoutés par le middleware via UPDATE.
    """

    def __init__(self):
        raw_url = os.environ.get("DATABASE_URL", "")
        self.db_url = raw_url.split("?")[0].strip()

        if not self.db_url:
            print("❌ [PostgresLogger] DATABASE_URL is empty. Logger disabled.", flush=True)
            self.disabled = True
            return

        self.disabled = False
        try:
            self._init_table()
            print("✅ [PostgresLogger] Initialized and table ready", flush=True)
        except Exception as e:
            print(f"⚠️ [PostgresLogger] Could not init table: {e}", flush=True)

    def _init_table(self):
        """Crée la table history_logs si elle n'existe pas."""
        conn = psycopg2.connect(self.db_url)
        cur = conn.cursor()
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
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            
            -- Index pour les UPDATE rapides par request_id
            CREATE INDEX IF NOT EXISTS idx_history_logs_request_id 
            ON history_logs(request_id);
        """)
        conn.commit()
        cur.close()
        conn.close()

    async def async_log_success_event(self, kwargs, response_obj, start_time, end_time):
        """Version asynchrone du logging."""
        if self.disabled:
            return
        await asyncio.to_thread(self.log_success_event, kwargs, response_obj, start_time, end_time)

    def log_success_event(self, kwargs, response_obj, start_time, end_time):
        """
        Log la requête et réponse en base.
        Note: À ce stade, les impacts ne sont PAS encore dans response_obj.
        Le middleware fera un UPDATE ensuite.
        """
        if self.disabled:
            return

        try:
            model = kwargs.get("model", "unknown")
            
            # Préparation des données
            messages = kwargs.get("messages", [])
            prompt_obj = _to_dict(messages)
            response_dict = _to_dict(response_obj)

            # Extraction de l'ID (crucial pour le UPDATE du middleware)
            request_id = None
            if isinstance(response_dict, dict):
                request_id = response_dict.get("id")
            elif hasattr(response_obj, "id"):
                request_id = response_obj.id

            # Metadata
            metadata = kwargs.get("metadata") or {}
            user_id = metadata.get("user_api_key_user_id", "unknown")
            end_user_id = (
                metadata.get("user_api_key_end_user_id") 
                or metadata.get("end_user_id") 
                or "unknown"
            )

            # Insertion SQL (sans impacts - ils viendront du middleware)
            conn = psycopg2.connect(self.db_url)
            cur = conn.cursor()

            cur.execute(
                """
                INSERT INTO history_logs
                    (user_id, end_user_id, request_id, model, prompt, response_json, 
                     impacts, impacts_source, start_time, end_time)
                VALUES
                    (%s, %s, %s, %s, %s, %s, NULL, NULL, %s, %s)
                """,
                (
                    user_id,
                    end_user_id,
                    request_id,
                    model,
                    Json(prompt_obj),
                    Json(response_dict),
                    start_time,
                    end_time,
                ),
            )
            conn.commit()
            cur.close()
            conn.close()

            print(f"✅ [PostgresLogger] INSERT done [ReqID: {request_id}] - Impacts will be added by middleware", flush=True)

        except Exception as e:
            import traceback
            traceback.print_exc()
            print(f"❌ [PostgresLogger] ERROR: {e}", flush=True)


# Instantiation pour LiteLLM
proxy_handler_instance = PostgresLogger()
