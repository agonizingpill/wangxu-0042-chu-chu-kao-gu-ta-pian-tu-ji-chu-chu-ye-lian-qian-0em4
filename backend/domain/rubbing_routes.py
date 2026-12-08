"""Submit a physical rubbing, see its classification and attach checked custody."""
from fastapi import APIRouter,Depends,Query
from core.access import allow
from core.db import transaction
from domain import evidence,excavation_registry as reg,projection_service,rubbing_catalog

router=APIRouter(prefix="/rubbings",tags=["Rubbing evidence dossier"])


@router.post("",status_code=202)
def submit(data: rubbing_catalog.RubbingInput,_user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return rubbing_catalog.submit(conn,data)


@router.get("")
def list_rubbings(state: str | None = Query(default=None, pattern="^(classifying|review|signed)$"),
                  batch_ref: str | None = Query(default=None, max_length=64),
                  limit: int = Query(default=200, ge=1, le=1000),
                  _user=Depends(allow())):
    with transaction() as conn:
        sql = "SELECT * FROM rubbing_dossiers WHERE 1=1"
        params: list = []
        if state:
            sql += " AND state=%s"
            params.append(state)
        if batch_ref:
            sql += " AND batch_ref=%s"
            params.append(batch_ref)
        sql += " ORDER BY registered_at, code LIMIT %s"
        params.append(limit)
        return {"rubbings": conn.execute(sql, params).fetchall()}


@router.get("/{code}")
def read(code: reg.Code,_user=Depends(allow())):
    with transaction() as conn:
        row=rubbing_catalog.fetch(conn,code)
        graphic=projection_service.lookup(conn,code)
        original=reg.source(conn,row["original"])
        verification=evidence.readback_status(row,original,graphic)
        return {
            "rubbing":row,
            "graphic_evidence":graphic,
            "original_imprint":original,
            "verification":verification,
            # Flat aliases so the used seal and hold reason are directly readable.
            "original_code":original["code"],
            "used_original":original["code"],
            "original_seal":original["source_seal"],
            "source_seal":original["source_seal"],
            "used_source_seal":original["source_seal"],
            "verify_reason":verification["reason"],
        }


@router.post("/{code}/classify",status_code=200)
def classify(code: reg.Code,_user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        rubbing_catalog.fetch(conn,code)
        return projection_service.classify_now(conn,code)


@router.post("/{code}/handover")
def attach(code: reg.Code,data:rubbing_catalog.BindInput,_user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return rubbing_catalog.link(conn,rubbing_catalog.fetch(conn,code,write=True),data)
