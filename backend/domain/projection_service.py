"""Persist LDA evidence tied to the original excavation."""
from core.errors import DomainError
from domain import evidence, lda_projection, mark_library, rubbing_catalog


def score(conn,code):
    dossier=rubbing_catalog.fetch(conn,code,write=True)
    if dossier["state"]!="classifying":
        raise DomainError(409,"Rubbing is no longer awaiting a graphic comparison")
    rows=mark_library.samples(conn,dossier["site"])
    mark_library.require_classes(rows)
    category,confidence,axes,digest=lda_projection.project(rows,dossier)
    original=conn.execute("SELECT * FROM source_imprints WHERE code=%s",(dossier["original"],)).fetchone()
    if original is None:
        raise DomainError(404,"Original source imprint not catalogued")
    verdict=evidence.assess(dossier,original,category,confidence)
    value=conn.execute(
        "INSERT INTO provenance_predictions(dossier,predicted_group,confidence,axes,reference_count,"
        "training_digest,evidence_distance,evidence_close,reason_code,verify_reason,resolved_at) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,now()) RETURNING *",
        (code,category,confidence,axes,len(rows),digest,verdict["distance"],verdict["close"],
         verdict["reason_code"],verdict["reason"]),
    ).fetchone()
    conn.execute("UPDATE rubbing_dossiers SET state='review' WHERE code=%s",(code,))
    return value


def classify_now(conn,code):
    """Run discrimination inline; a completed result is returned unchanged."""
    existing=lookup(conn,code)
    if existing is not None:
        return existing
    try:
        return score(conn,code)
    except DomainError as exc:
        if exc.status == 409:
            existing=lookup(conn,code)
            if existing is not None:
                return existing
        raise


def lookup(conn,code):
    return conn.execute("SELECT * FROM provenance_predictions WHERE dossier=%s",(code,)).fetchone()
