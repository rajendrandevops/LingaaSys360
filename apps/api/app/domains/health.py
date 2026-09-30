from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {
        "data": {
            "status": "ok",
            "service": "lingaasys360-api",
            "monitoring_agent": "not_implemented",
        }
    }
