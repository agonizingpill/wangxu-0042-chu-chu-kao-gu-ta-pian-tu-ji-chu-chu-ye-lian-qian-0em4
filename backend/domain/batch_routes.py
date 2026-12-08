"""Idempotent batch intake for the 104-reference / 120-rubbing wave."""
from fastapi import APIRouter,Depends
from fastapi.responses import JSONResponse

from core.access import allow
from core.db import transaction
from domain import batch_intake

router=APIRouter(tags=["Batch registration and retry"])


def _accept(data: batch_intake.IntakeBatch,_user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        result, created = batch_intake.accept(conn, data)
    if not created:
        # A retried batch_ref replays the recorded outcome with HTTP 200 and
        # never inserts reference copies or signs anything a second time.
        return JSONResponse(status_code=200, content=result)
    return result


# The unified intake is published under the primary path and the two resource
# shapes operators may reach for; all share the same idempotent ledger.
for path in ("/intake/batches", "/batches", "/descriptors/batch", "/rubbings/batch"):
    router.add_api_route(path, _accept, methods=["POST"], status_code=201)


@router.get("/intake/batches/{batch_ref}")
@router.get("/batches/{batch_ref}")
def batch_detail(batch_ref: str,_user=Depends(allow())):
    with transaction() as conn:
        return batch_intake.batch_status(conn,batch_ref)
