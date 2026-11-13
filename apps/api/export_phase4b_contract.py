"""Export the source-defined API contract without dotenv, requests or DB access."""

import json
import os
from pathlib import Path


def main():
    for name in tuple(os.environ):
        if name.startswith("LINGAASYS_"):
            del os.environ[name]
    os.environ["LINGAASYS_ENVIRONMENT"] = "test"
    os.environ["LINGAASYS_DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
    from app.core.config import Settings, get_settings

    Settings.model_config["env_file"] = None
    get_settings.cache_clear()
    from sqlalchemy import event
    from sqlalchemy.engine import Engine

    @event.listens_for(Engine, "do_connect")
    def no_connection(*args, **kwargs):
        raise RuntimeError("Contract export must never connect to any database")

    from app.main import create_app

    schema = create_app().openapi()
    paths = {
        key: value
        for key, value in schema["paths"].items()
        if key.startswith(("/api/v1/attendance/", "/api/v1/monitoring/", "/api/v1/live-view/"))
        or key == "/api/v1/productivity/analytics"
    }
    referenced = set()

    def collect(value):
        if isinstance(value, dict):
            ref = value.get("$ref", "")
            if ref.startswith("#/components/schemas/"):
                name = ref.rsplit("/", 1)[-1]
                if name not in referenced:
                    referenced.add(name)
                    collect(schema["components"]["schemas"][name])
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(paths)
    result = {
        "openapi": schema["openapi"],
        "info": {
            "title": "LingaaSys360 Phase 4B backend foundation",
            "version": "4B.1",
            "description": "Source contract only. Database migration and explicit activation are pending; collection and streaming remain unavailable.",
        },
        "paths": paths,
        "components": {
            "schemas": {key: schema["components"]["schemas"][key] for key in sorted(referenced)},
            "securitySchemes": schema["components"].get("securitySchemes", {}),
        },
    }
    output = Path(__file__).resolve().parents[2] / "docs/contracts/phase4/openapi.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Exported {len(paths)} paths / {len(referenced)} schemas without database access")


if __name__ == "__main__":
    main()
