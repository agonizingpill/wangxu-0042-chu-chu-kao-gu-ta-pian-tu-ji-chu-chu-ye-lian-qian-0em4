"""Register the permanent excavation site, grid and sealed original mark."""
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints
from core.errors import DomainError

Code = Annotated[str,StringConstraints(pattern=r"^[A-Z0-9][A-Z0-9-]{2,35}$")]
Label = Annotated[str,StringConstraints(strip_whitespace=True,min_length=3,max_length=120)]


class MarkGroup(StrEnum):
    ring = "ring"
    wedge = "wedge"
    meander = "meander"


# Canonical measured glyph of each registered mark family. Used when an
# original imprint is catalogued without its own ruler readings and as the
# fixed anchor for the count-independent evidence closeness check.
GROUP_CANONICAL: dict[MarkGroup, tuple[int, float, float, int]] = {
    MarkGroup.ring: (13, 0.84, 6.3, 1),
    MarkGroup.wedge: (7, 0.26, 3.0, 4),
    MarkGroup.meander: (22, 0.49, 10.0, 6),
}


class SiteInput(BaseModel):
    code: Code
    site_label: Label
    sending_museum: Label
    receiving_museum: Label


class GridInput(BaseModel):
    code: Code
    grid_label: Label


class OriginalInput(BaseModel):
    code: Code
    site: Code
    findspot: Code
    source_seal: Code
    mark_group: MarkGroup
    strokes: int | None = Field(default=None, ge=1, le=60, strict=True)
    roundness: float | None = Field(default=None, ge=0, le=1)
    spacing_mm: float | None = Field(default=None, gt=0, le=200)
    forks: int | None = Field(default=None, ge=0, le=24, strict=True)


def source(conn,code):
    row = conn.execute("SELECT * FROM source_imprints WHERE code=%s",(code,)).fetchone()
    if row is None:
        raise DomainError(404,"Original source imprint not catalogued")
    return row


def ensure_origin(original,site,findspot):
    if (original["site"],original["findspot"]) != (site,findspot):
        raise DomainError(409,"Original imprint must match the excavation site and grid of the record")


def add_site(conn,data):
    if data.sending_museum==data.receiving_museum:
        raise DomainError(409,"Source and receiving desks must belong to separate collections")
    return conn.execute(
        "INSERT INTO excavation_sites(code,site_label,sending_museum,receiving_museum) "
        "VALUES (%s,%s,%s,%s) RETURNING *",(data.code,data.site_label,data.sending_museum,data.receiving_museum),
    ).fetchone()


def add_grid(conn,site,data):
    return conn.execute("INSERT INTO findspots(site,code,grid_label) VALUES (%s,%s,%s) RETURNING *",
                        (site,data.code,data.grid_label)).fetchone()


def add_original(conn,data):
    canonical = GROUP_CANONICAL[data.mark_group]
    strokes = data.strokes if data.strokes is not None else canonical[0]
    roundness = data.roundness if data.roundness is not None else canonical[1]
    spacing_mm = data.spacing_mm if data.spacing_mm is not None else canonical[2]
    forks = data.forks if data.forks is not None else canonical[3]
    return conn.execute(
        "INSERT INTO source_imprints(code,site,findspot,source_seal,mark_group,"
        "strokes,roundness,spacing_mm,forks) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *",
        (data.code,data.site,data.findspot,data.source_seal,data.mark_group.value,
         strokes,roundness,spacing_mm,forks),
    ).fetchone()
