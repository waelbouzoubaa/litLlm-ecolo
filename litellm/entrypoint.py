#!/usr/bin/env python3
"""
Entrypoint custom pour LiteLLM Proxy avec EcoLogits.
Initialise EcoLogits AVANT de lancer la CLI litellm standard.
"""

import sys
import os

# ============================================================
# 1. INITIALISER ECOLOGITS EN PREMIER (CRITIQUE!)
# ============================================================
from ecologits import EcoLogits
print("🌿 [Entrypoint] EcoLogits initialization...", flush=True)
EcoLogits.init(providers=["litellm"])
print("✅ [Entrypoint] EcoLogits initialized", flush=True)

# ============================================================
# 2. INJECTER LE MIDDLEWARE ET LES ROUTES DASHBOARD
# ============================================================
def inject_middleware_and_routes():
    """Injecte le middleware et les routes après la création de l'app."""
    try:
        from litellm.proxy.proxy_server import app
        from ecologits_middleware import EcoLogitsImpactsMiddleware
        from dashboard_api import router as dashboard_router
        
        # Injecter le middleware
        middleware_names = [m.cls.__name__ for m in app.user_middleware if hasattr(m, 'cls')]
        if 'EcoLogitsImpactsMiddleware' not in middleware_names:
            app.add_middleware(EcoLogitsImpactsMiddleware)
            print("✅ [Entrypoint] EcoLogits middleware injected", flush=True)
        
        # Injecter les routes dashboard
        app.include_router(dashboard_router)
        print("✅ [Entrypoint] Dashboard API routes injected", flush=True)
        
    except Exception as e:
        print(f"⚠️ [Entrypoint] Could not inject middleware/routes: {e}", flush=True)

# Injecter maintenant
inject_middleware_and_routes()

# ============================================================
# 3. LANCER LA CLI LITELLM
# ============================================================
if __name__ == "__main__":
    print("""
╔══════════════════════════════════════════════════════════╗
║     LiteLLM Proxy + EcoLogits Custom Entrypoint          ║
╠══════════════════════════════════════════════════════════╣
║  Dashboard API: /dashboard/...                           ║
╚══════════════════════════════════════════════════════════╝
""", flush=True)

    # Préparer les arguments CLI
    config_path = os.environ.get("LITELLM_CONFIG_PATH", "/app/config.yaml")
    host = os.environ.get("LITELLM_HOST", "0.0.0.0")
    port = os.environ.get("LITELLM_PORT", "4000")
    
    # Simuler les arguments de ligne de commande
    sys.argv = [
        "litellm",
        "--config", config_path,
        "--host", host,
        "--port", port,
        "--detailed_debug"
    ]
    
    print(f"📋 [Entrypoint] Config: {config_path}", flush=True)
    print(f"🌐 [Entrypoint] Starting on {host}:{port}", flush=True)
    
    # Lancer la CLI litellm (qui gère tout le reste)
    from litellm.proxy.proxy_cli import run_server
    run_server()
