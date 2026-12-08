"""Bulk registration of reference marks and pending rubbings in one batch.

The batch ledger makes a retried 补录 (supplementary intake) take effect once:
the same ``batch_ref`` with the same payload replays the recorded outcome;
natural primary keys (descriptor ``ref``, rubbing ``code``) and the job queue
provide a second layer of idempotency for retries without a batch reference.
"""
import json
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any

from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from core.errors import DomainError
from core.jobs import enqueue
from domain import mark_library, rubbing_catalog
from domain import excavation_registry as reg

MAX_BATCH_ITEMS = 500


class IntakeBatch(BaseModel):
    # Plain text on purpose: batch references are client idempotency keys and
    # may carry the caller's own naming (dates, attempt ids, Chinese task ids).
    batch_ref: str | None = Field(default=None, min_length=1, max_length=64)
    references: list[mark_library.KnownGlyph] = Field(default_factory=list, max_length=MAX_BATCH_ITEMS)
    rubbings: list[rubbing_catalog.RubbingInput] = Field(default_factory=list, max_length=MAX_BATCH_ITEMS)


def payload_digest(data: IntakeBatch) -> str:
    canonical = json.dumps(
        data.model_dump(mode="json"), sort_keys=True, ensure_ascii=False,
        separators=(",", ":"),
    )
    return sha256(canonical.encode("utf-8")).hexdigest()


def _check_reference_origin(conn, item: mark_library.KnownGlyph) -> None:
    if item.original is None:
        return
    original = reg.source(conn, item.original)
    if original["site"] != item.site:
        raise DomainError(409, f"Reference {item.ref} links original {item.original} from another site")
    if original["mark_group"] != item.mark_group.value:
        raise DomainError(
            409,
            f"Reference {item.ref} group {item.mark_group.value} does not match original "
            f"{item.original} group {original['mark_group']}",
        )


def _existing_job(conn, code: str) -> dict[str, Any] | None:
    return conn.execute(
        "SELECT id, kind, status FROM jobs WHERE kind='project_rubbing_glyph' "
        "AND payload->>'code'=%s ORDER BY id DESC LIMIT 1",
        (code,),
    ).fetchone()


def accept(conn, data: IntakeBatch) -> tuple[dict[str, Any], bool]:
    """Register the batch. Returns (response body, created_now)."""
    digest = payload_digest(data)
    batch_ref = data.batch_ref

    if batch_ref is not None:
        prior = conn.execute(
            "SELECT * FROM registration_batches WHERE batch_ref=%s", (batch_ref,),
        ).fetchone()
        if prior is not None:
            if prior["payload_digest"] != digest:
                raise DomainError(
                    409,
                    f"Batch {batch_ref} was already accepted with a different payload; "
                    "use a new batch_ref for a new supplement",
                )
            conn.execute(
                "UPDATE registration_batches SET status='replayed', replayed_at=now() "
                "WHERE batch_ref=%s", (batch_ref,),
            )
            result = dict(prior["result"])
            result["replayed"] = True
            return result, False

    # ---- reference marks (the 80-copy supplement lives here) ---------------
    inserted_refs = 0
    present_refs = 0
    originals_touched: set[str] = set()
    for item in data.references:
        _check_reference_origin(conn, item)
        _row, inserted = mark_library.upsert(conn, item)
        inserted_refs += int(inserted)
        present_refs += int(not inserted)
        if item.original is not None:
            originals_touched.add(item.original)

    totals_by_original = {
        original: mark_library.count_for_original(conn, original)
        for original in sorted(originals_touched)
    }

    # ---- rubbings (120 pending items in the same batch) --------------------
    inserted_rubbings = 0
    present_rubbings = 0
    job_records: list[dict[str, Any]] = []
    sites_checked: set[str] = set()
    now = datetime.now(timezone.utc)
    for item in data.rubbings:
        shape = reg.source(conn, item.original)
        reg.ensure_origin(shape, item.site, item.findspot)
        sites_checked.add(item.site)
        row = conn.execute(
            "INSERT INTO rubbing_dossiers(code,original,site,findspot,cabinet_ref,photo_digest,"
            "strokes,roundness,spacing_mm,forks,batch_ref,registered_at) "
            "VALUES (%(code)s,%(original)s,%(site)s,%(findspot)s,%(cabinet_ref)s,%(photo_digest)s,"
            "%(strokes)s,%(roundness)s,%(spacing_mm)s,%(forks)s,%(batch_ref)s,%(registered_at)s) "
            "ON CONFLICT (code) DO NOTHING RETURNING code",
            {**item.model_dump(), "batch_ref": batch_ref, "registered_at": now},
        ).fetchone()
        if row is not None:
            inserted_rubbings += 1
            job = enqueue(conn, "project_rubbing_glyph", {"code": item.code})
            job_records.append({"code": item.code, "job_id": job["id"], "job_status": job["status"],
                               "registered": True})
        else:
            present_rubbings += 1
            existing_job = _existing_job(conn, item.code)
            job_records.append({
                "code": item.code,
                "job_id": existing_job["id"] if existing_job else None,
                "job_status": existing_job["status"] if existing_job else None,
                "registered": False,
            })

    # Every site involved must keep the three-class tray the LDA needs; the
    # batch's own freshly inserted references are visible in this transaction.
    for site in sites_checked:
        mark_library.require_classes(mark_library.samples(conn, site))

    result: dict[str, Any] = {
        "batch_ref": batch_ref,
        "payload_digest": digest,
        "replayed": False,
        "accepted_at": now.isoformat(),
        "references": {
            "received": len(data.references),
            "inserted": inserted_refs,
            "already_present": present_refs,
            "total_for_original": totals_by_original,
        },
        "rubbings": {
            "received": len(data.rubbings),
            "inserted": inserted_rubbings,
            "already_present": present_rubbings,
            "jobs": job_records,
        },
    }

    if batch_ref is not None:
        conn.execute(
            "INSERT INTO registration_batches(batch_ref,kind,payload_digest,reference_count,"
            "rubbing_count,inserted_references,inserted_rubbings,status,result) "
            "VALUES (%s,'intake_batch',%s,%s,%s,%s,%s,'accepted',%s)",
            (batch_ref, digest, len(data.references), len(data.rubbings),
             inserted_refs, inserted_rubbings, Jsonb(result)),
        )
    return result, True


def batch_status(conn, batch_ref: str) -> dict[str, Any]:
    batch = conn.execute(
        "SELECT * FROM registration_batches WHERE batch_ref=%s", (batch_ref,),
    ).fetchone()
    if batch is None:
        raise DomainError(404, "Registration batch not recorded")
    codes = [item["code"] for item in batch["result"].get("rubbings", {}).get("jobs", [])]
    items = []
    for code in codes:
        dossier = conn.execute(
            "SELECT code,state,registered_at FROM rubbing_dossiers WHERE code=%s", (code,),
        ).fetchone()
        prediction = conn.execute(
            "SELECT predicted_group,confidence,evidence_close,reason_code,resolved_at "
            "FROM provenance_predictions WHERE dossier=%s", (code,),
        ).fetchone()
        if dossier is None:
            continue
        elapsed_ms = None
        if prediction is not None and prediction["resolved_at"] is not None and dossier["registered_at"] is not None:
            elapsed_ms = round(
                (prediction["resolved_at"] - dossier["registered_at"]).total_seconds() * 1000, 1,
            )
        items.append({
            "code": code,
            "state": dossier["state"],
            "discriminable": prediction is not None,
            "predicted_group": prediction["predicted_group"] if prediction else None,
            "confidence": prediction["confidence"] if prediction else None,
            "evidence_close": prediction["evidence_close"] if prediction else None,
            "reason_code": prediction["reason_code"] if prediction else None,
            "registration_to_readback_ms": elapsed_ms,
        })
    return {"batch": batch, "items": items}
