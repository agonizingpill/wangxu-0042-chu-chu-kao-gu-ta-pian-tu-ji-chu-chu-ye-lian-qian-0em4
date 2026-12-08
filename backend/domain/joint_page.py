"""Complete ordered signatures at two institutions only after confirmed custody."""
from pydantic import BaseModel
from core.config import SIGN_CONFIDENCE_MIN
from core.errors import DomainError
from domain import custody_book, evidence, excavation_registry as reg, projection_service


class SenderSign(BaseModel):
    note_ref:reg.Code


class ReceiverSign(SenderSign):
    page_ref:reg.Code


def requirements(conn,row):
    if row["state"]!="review":
        raise DomainError(409,"Graphic evidence must be ready and the provenance page unsealed")
    if row["transfer_ref"] is None:
        raise DomainError(409,"A findspot custody handover is required before desk signatures")
    transfer=custody_book.verify(conn,row,row["transfer_ref"])
    original=reg.source(conn,row["original"])
    classifier=projection_service.lookup(conn,row["code"])
    if classifier is None:
        raise DomainError(409,"Graphic comparison result is not readable yet")
    if classifier["predicted_group"]!=original["mark_group"] or classifier["confidence"]<SIGN_CONFIDENCE_MIN:
        raise DomainError(409,"Compared graphical marks do not corroborate the recorded original")
    # Count-independent evidence closeness: supplementary copies of one original
    # must never turn a divergent boundary rubbing into a signable item.
    verdict=evidence.assess(row,original,classifier["predicted_group"],classifier["confidence"])
    if not verdict["close"]:
        raise DomainError(409,verdict["reason"] or "Boundary rubbing evidence is not close enough to the original")
    site=conn.execute("SELECT * FROM excavation_sites WHERE code=%s",(row["site"],)).fetchone()
    return transfer,original,classifier,site


def signature(conn,code,desk,institution,actor,note):
    return conn.execute(
        "INSERT INTO provenance_signatures(dossier,desk,institution,user_name,note_ref) "
        "VALUES (%s,%s,%s,%s,%s) RETURNING *",(code,desk,institution,actor,note),
    ).fetchone()


def existing_signature(conn,code,desk):
    return conn.execute(
        "SELECT * FROM provenance_signatures WHERE dossier=%s AND desk=%s",(code,desk),
    ).fetchone()


def existing_page(conn,code):
    return conn.execute("SELECT * FROM provenance_pages WHERE dossier=%s",(code,)).fetchone()


def send(conn,row,body,actor):
    code=row["code"]
    # Retry of the source-desk sign must take effect exactly once and preserve
    # the original signature record instead of colliding on the primary key.
    prior=existing_signature(conn,code,"sender")
    if prior is not None:
        return prior
    _,_,_,site=requirements(conn,row)
    return signature(conn,code,"sender",site["sending_museum"],actor,body.note_ref)


def receive(conn,row,body,actor):
    code=row["code"]
    # A retried receiving sign replays the finalized page and both signatures.
    page=existing_page(conn,code)
    if page is not None:
        return inspect(conn,code)
    handover,original,projection,site=requirements(conn,row)
    author=conn.execute(
        "SELECT user_name FROM provenance_signatures WHERE dossier=%s AND desk='sender'",(code,),
    ).fetchone()
    if author is None or author["user_name"]==actor:
        raise DomainError(409,"Receiving desk needs an earlier independent source desk signature")
    signature(conn,code,"receiver",site["receiving_museum"],actor,body.note_ref)
    conn.execute(
        "INSERT INTO provenance_pages(dossier,page_ref,handover_ref,source_seal,descriptor_digest,finalized_by) "
        "VALUES (%s,%s,%s,%s,%s,%s)",(code,body.page_ref,handover["ref"],original["source_seal"],
                                      projection["training_digest"],actor),
    )
    conn.execute("UPDATE rubbing_dossiers SET state='signed' WHERE code=%s",(code,))
    return inspect(conn,code)


def inspect(conn,code):
    page=existing_page(conn,code)
    if page is None:
        raise DomainError(404,"Joint provenance page has not been countersigned")
    signatures=conn.execute(
        "SELECT * FROM provenance_signatures WHERE dossier=%s ORDER BY CASE desk WHEN 'sender' THEN 0 ELSE 1 END",
        (code,),
    ).fetchall()
    return {"page":page,"signatures":signatures}
