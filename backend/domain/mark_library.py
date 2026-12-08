"""Measured graphic descriptors for comparative cataloguing."""
from pydantic import BaseModel,Field
from core.errors import DomainError
from domain import excavation_registry as reg


class Glyph(BaseModel):
    strokes:int=Field(ge=1,le=60,strict=True)
    roundness:float=Field(ge=0,le=1)
    spacing_mm:float=Field(gt=0,le=200)
    forks:int=Field(ge=0,le=24,strict=True)


class KnownGlyph(Glyph):
    ref:reg.Code
    site:reg.Code
    mark_group:reg.MarkGroup
    # Specific ring/original seal this reference copy was registered for.
    # Optional for historical trays; when present it must match the site/group.
    original:reg.Code | None = None


def _insert_sql():
    return (
        "INSERT INTO known_mark_descriptors(ref,site,mark_group,original,"
        "strokes,roundness,spacing_mm,forks) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *"
    )


def add(conn,data):
    return conn.execute(
        _insert_sql(),
        (data.ref,data.site,data.mark_group.value,data.original,
         data.strokes,data.roundness,data.spacing_mm,data.forks),
    ).fetchone()


def upsert(conn,data):
    """Insert a reference descriptor once; replays return the existing row."""
    row = conn.execute(
        "INSERT INTO known_mark_descriptors(ref,site,mark_group,original,"
        "strokes,roundness,spacing_mm,forks) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (ref) DO NOTHING RETURNING *",
        (data.ref,data.site,data.mark_group.value,data.original,
         data.strokes,data.roundness,data.spacing_mm,data.forks),
    ).fetchone()
    if row is not None:
        return row, True
    existing = conn.execute(
        "SELECT * FROM known_mark_descriptors WHERE ref=%s",(data.ref,),
    ).fetchone()
    return existing, False


def count_for_original(conn,original):
    return conn.execute(
        "SELECT count(*) AS n FROM known_mark_descriptors WHERE original=%s",(original,),
    ).fetchone()["n"]


def samples(conn,site):
    return conn.execute(
        "SELECT ref,original,mark_group,strokes,roundness,spacing_mm,forks "
        "FROM known_mark_descriptors WHERE site=%s ORDER BY ref LIMIT 5000",(site,),
    ).fetchall()


def require_classes(samples):
    counts={group.value:sum(r["mark_group"]==group for r in samples) for group in reg.MarkGroup}
    if min(counts.values())<5:
        raise DomainError(409,"Site reference tray needs five descriptors of each source mark group")
