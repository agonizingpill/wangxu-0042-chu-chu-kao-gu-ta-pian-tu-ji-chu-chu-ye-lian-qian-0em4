import os


def required(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(f"{name} is required")
    return value


DATABASE_URL = required("DATABASE_URL")
REDIS_URL = required("REDIS_URL")
PROJECT_ID = required("PROJECT_ID")
JWT_SECRET = required("JWT_SECRET")
if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET requires at least 32 characters")
SEED_DEMO = os.environ.get("SEED_DEMO", "").lower() == "true"
WORKER_KEY = f"{PROJECT_ID}:worker:heartbeat"
# Normalized feature distance (see domain/evidence.py) within which a rubbing
# is treated as evidence-close to its bound original. Reference copy counts do
# not participate in this check.
EVIDENCE_DISTANCE_LIMIT = float(os.environ.get("EVIDENCE_DISTANCE_LIMIT", "2.0"))
SIGN_CONFIDENCE_MIN = float(os.environ.get("SIGN_CONFIDENCE_MIN", "0.65"))
