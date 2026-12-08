#!/usr/bin/env python3
"""Acceptance scenario for the ring-original supplement wave (task wangxu-0042).

Runs against a live stack (direct API or the nginx gateway):

    ACCEPTANCE_BASE_URL=http://127.0.0.1:19621 \
    python -m scripts.acceptance_batch

It reproduces the briefed case:
  * 80 supplementary reference copies of the SAME ring original STAMP-N7,
    inside a batch of 104 reference marks together with 120 pending rubbings;
  * a genuinely close boundary rubbing is classified ring and completes the
    two-museum sign-off;
  * a count-inflated boundary rubbing that is NOT close to STAMP-N7 stays
    unsignable (the evidence gate is independent of reference copy counts);
  * retrying the batch and the sign calls takes effect once and never loses
    the signed provenance pages / signatures;
  * per-item registration -> discriminable read-back P95 is <= 35 s;
  * rubbing read-back exposes the used original seal and the verification
    reason.

The script is HTTP-only and exits non-zero when any invariant fails.
"""
import hashlib
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = os.environ.get("ACCEPTANCE_BASE_URL", "http://127.0.0.1:19621").rstrip("/")
ADMIN_USER = os.environ.get("DEMO_ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("DEMO_ADMIN_PASSWORD", "admin-wangxu-demo")
OPERATOR_USER = os.environ.get("DEMO_OPERATOR_USER", "operator")
OPERATOR_PASS = os.environ.get("DEMO_OPERATOR_PASSWORD", "operator-wangxu-demo")
VIEWER_USER = os.environ.get("DEMO_VIEWER_USER", "viewer")
VIEWER_PASS = os.environ.get("DEMO_VIEWER_PASSWORD", "viewer-wangxu-demo")

SITE = "SITE-N12"
GRID = "GRID-C7"
ORIGINAL = "STAMP-N7"
SEAL = "SEAL-N7"
BATCH_REF = "BATCH-WANGXU-0042"
SUP_COUNT = 80
REF_TOTAL = 104
RUB_COUNT = 120
P95_LIMIT_MS = 35_000

failures: list[str] = []
checks = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global checks
    checks += 1
    mark = "PASS" if condition else "FAIL"
    print(f"[{mark}] {name}" + (f" -- {detail}" if detail else ""))
    if not condition:
        failures.append(f"{name} :: {detail}")


class Client:
    def __init__(self):
        self.token = None

    def call(self, method: str, path: str, body=None, token=None, allow_status=()):
        headers = {"Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        tok = token if token is not None else self.token
        if tok:
            headers["Authorization"] = "Bearer " + tok
        req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read().decode("utf-8")
                status = resp.status
                out = json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8")
            try:
                out = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                out = {"raw": raw}
            status = exc.code
        if status not in allow_status and not (200 <= status < 300):
            raise AssertionError(f"{method} {path} -> {status}: {out}")
        return status, out

    def login(self, username: str, password: str) -> None:
        _, out = self.call("POST", "/auth/login", {"username": username, "password": password})
        self.token = out["access_token"]


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ring_supplement(i: int) -> dict:
    """Deterministic small jitter around the STAMP-N7 ring canon (13,.84,6.3,1)."""
    return {
        "ref": f"REF-R7-SUP-{i:03d}",
        "site": SITE,
        "mark_group": "ring",
        "original": ORIGINAL,
        "strokes": 13 + (i % 3 - 1),
        "roundness": round(0.84 + (i % 5 - 2) * 0.017, 4),
        "spacing_mm": round(6.3 + (i * 3 % 7 - 3) * 0.11, 3),
        "forks": max(0, 1 + (i * 5 % 4 - 1)),
    }


def extra_reference(idx: int, group: str, base: tuple) -> dict:
    g, strokes, roundness, spacing, forks = group, *base
    return {
        "ref": f"REF-EXT-{group.upper()}-{idx:02d}",
        "site": SITE,
        "mark_group": g,
        "strokes": strokes + (idx % 3 - 1),
        "roundness": round(roundness + (idx % 5 - 2) * 0.017, 4),
        "spacing_mm": round(spacing + (idx * 3 % 7 - 3) * 0.11, 3),
        "forks": max(0, forks + (idx * 5 % 4 - 1)),
    }


def rubbing(code: str, strokes: int, roundness: float, spacing: float, forks: int) -> dict:
    return {
        "code": code,
        "original": ORIGINAL,
        "site": SITE,
        "findspot": GRID,
        "cabinet_ref": f"CAB-{code}",
        "photo_digest": sha256_hex(f"photo:{code}"),
        "strokes": strokes,
        "roundness": roundness,
        "spacing_mm": spacing,
        "forks": forks,
    }


def percentile(values: list[float], p: float) -> float:
    if not values:
        return float("inf")
    ordered = sorted(values)
    k = (len(ordered) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(ordered) - 1)
    frac = k - lo
    return ordered[lo] * (1 - frac) + ordered[hi] * frac


def main() -> int:
    print(f"== acceptance against {BASE} at {datetime.now(timezone.utc).isoformat()}")
    admin = Client()
    admin.login(ADMIN_USER, ADMIN_PASS)
    operator = Client()
    operator.login(OPERATOR_USER, OPERATOR_PASS)
    viewer = Client()
    viewer.login(VIEWER_USER, VIEWER_PASS)

    # Base world from the demo seed must be present.
    _, orig = admin.call("GET", f"/originals/{ORIGINAL}")
    check("seeded ring original STAMP-N7 readable", orig["code"] == ORIGINAL and orig["source_seal"] == SEAL,
          json.dumps(orig, ensure_ascii=False))

    references = [ring_supplement(i) for i in range(1, SUP_COUNT + 1)]
    canon = {"ring": (13, 0.84, 6.3, 1), "wedge": (7, 0.26, 3.0, 4), "meander": (22, 0.49, 10.0, 6)}
    for idx in range(1, 9):
        references.append(extra_reference(idx, "ring", canon["ring"]))
        references.append(extra_reference(idx, "wedge", canon["wedge"]))
        references.append(extra_reference(idx, "meander", canon["meander"]))
    check("batch reference count is exactly 104 (80 same-original supplements)", len(references) == REF_TOTAL,
          f"got {len(references)}")

    # Hero: a boundary rubbing that stays evidence-close to STAMP-N7.
    close_code = "RUB-BND-CLOSE"
    # Trap: the 80 extra same-original copies pull this fringe vector back to
    # ring (confidence 1.0 on the supplemented tray), but its physical
    # distance to STAMP-N7 (3.14 > tolerance 2.0) means the count-independent
    # evidence gate must still refuse it.
    far_code = "RUB-BND-FAR"
    rubbings = [
        rubbing(close_code, 12, 0.78, 5.8, 2),
        rubbing(far_code, 10, 0.55, 5.6, 2),
    ]
    for i in range(1, RUB_COUNT - 1):
        # Ordinary close ring impressions with deterministic light jitter.
        rubbings.append(rubbing(
            f"RUB-BATCH-{i:03d}",
            13 + (i % 3 - 1),
            round(0.84 + (i % 5 - 2) * 0.012, 4),
            round(6.3 + (i * 3 % 7 - 3) * 0.10, 3),
            max(0, 1 + (i * 5 % 4 - 1)),
        ))
    check("batch rubbing count is exactly 120", len(rubbings) == RUB_COUNT, f"got {len(rubbings)}")

    batch_body = {"batch_ref": BATCH_REF, "references": references, "rubbings": rubbings}

    t_batch_start = time.perf_counter()
    status, first = operator.call("POST", "/intake/batches", batch_body, allow_status=(201, 200))
    batch_wall_ms = (time.perf_counter() - t_batch_start) * 1000
    check("first batch accepted 201", status == 201 and first.get("replayed") is False,
          f"status={status} body={json.dumps(first, ensure_ascii=False)[:300]}")
    print(f"   batch POST wall time {batch_wall_ms:.0f} ms")
    check("batch reports 104 references inserted", first["references"]["received"] == 104
          and first["references"]["inserted"] == 104, json.dumps(first["references"], ensure_ascii=False))
    check("batch reports 120 rubbings inserted with jobs", first["rubbings"]["received"] == 120
          and first["rubbings"]["inserted"] == 120 and len(first["rubbings"]["jobs"]) == 120,
          json.dumps({k: v for k, v in first["rubbings"].items() if k != "jobs"}, ensure_ascii=False))
    check("80 supplements linked to STAMP-N7; total linked copies 88 (8 seeded + 80)",
          first["references"]["total_for_original"].get(ORIGINAL) == 88,
          json.dumps(first["references"]["total_for_original"], ensure_ascii=False))

    # Wait for every item to become discriminable via the batch status feed.
    deadline = time.time() + 60
    items = []
    while time.time() < deadline:
        _, st = admin.call("GET", f"/intake/batches/{BATCH_REF}")
        items = st["items"]
        if len(items) == RUB_COUNT and all(it["discriminable"] for it in items):
            break
        time.sleep(0.2)
    readable = [it for it in items if it["discriminable"]]
    check("all 120 rubbings are discriminable (prediction readable)", len(readable) == RUB_COUNT,
          f"{len(readable)}/120")

    server_lat = [it["registration_to_readback_ms"] for it in readable
                  if it["registration_to_readback_ms"] is not None]
    p95_server = percentile(server_lat, 0.95)
    p50_server = statistics.median(server_lat) if server_lat else float("inf")
    print(f"   server registration->readback ms: p50={p50_server:.0f} p95={p95_server:.0f} "
          f"max={max(server_lat or [float('inf')]):.0f}")
    check("P95 registration->discriminable readback <= 35 s (server timestamps)",
          p95_server <= P95_LIMIT_MS, f"p95={p95_server:.0f} ms")

    # Client-side polling measurement, started at batch commit response.
    pending = {r["code"] for r in rubbings}
    client_lat: dict[str, float] = {}
    t0 = time.perf_counter()
    while pending and time.perf_counter() - t0 < 60:
        for code in list(pending):
            _, rub = viewer.call("GET", f"/rubbings/{code}")
            if rub.get("graphic_evidence"):
                client_lat[code] = (time.perf_counter() - t0) * 1000
                pending.discard(code)
        if pending:
            time.sleep(0.05)
    client_p95 = percentile(list(client_lat.values()), 0.95)
    print(f"   client poll readback ms: p95={client_p95:.0f} max={max(client_lat.values() or [0]):.0f}")
    check("P95 client-observed readback latency <= 35 s", client_p95 <= P95_LIMIT_MS,
          f"p95={client_p95:.0f} ms, missing={len(pending)}")

    # Inspect the two boundary cases through the required read-back.
    _, close_view = viewer.call("GET", f"/rubbings/{close_code}")
    _, far_view = viewer.call("GET", f"/rubbings/{far_code}")
    close_ev = close_view["graphic_evidence"]
    far_ev = far_view["graphic_evidence"]
    print(f"   close boundary: group={close_ev['predicted_group']} conf={close_ev['confidence']:.3f} "
          f"dist={close_ev.get('evidence_distance')} close={close_ev.get('evidence_close')} "
          f"reason={close_ev.get('reason_code')}")
    print(f"   far trap:       group={far_ev['predicted_group']} conf={far_ev['confidence']:.3f} "
          f"dist={far_ev.get('evidence_distance')} close={far_ev.get('evidence_close')} "
          f"reason={far_ev.get('reason_code')}")

    check("readback shows the used original seal",
          far_view.get("used_original") == ORIGINAL and far_view.get("used_source_seal") == SEAL
          and far_view["original_imprint"]["source_seal"] == SEAL,
          json.dumps({k: far_view.get(k) for k in ("used_original", "used_source_seal")}, ensure_ascii=False))
    check("count inflation pulls the trap back to ring with high confidence",
          far_ev["predicted_group"] == "ring" and far_ev["confidence"] >= 0.65,
          f"group={far_ev['predicted_group']} conf={far_ev['confidence']:.3f}")
    check("far boundary carries the EVIDENCE_DIVERGENCE pending-verification reason",
          far_view["verification"]["status"] == "pending_verification"
          and far_view["verification"]["reason_code"] == "EVIDENCE_DIVERGENCE"
          and bool(far_view["verification"]["reason"])
          and ORIGINAL in far_view["verification"]["reason"] and SEAL in far_view["verification"]["reason"],
          far_view["verification"].get("reason", ""))
    check("far boundary is flagged not close to the original",
          far_view["verification"]["close_enough"] is False
          and (far_view["verification"]["evidence_distance"] or 0) > 2.0,
          f"distance={far_view['verification'].get('evidence_distance')}")
    check("close boundary passes the evidence closeness gate",
          close_view["verification"]["close_enough"] is True
          and close_ev["predicted_group"] == "ring"
          and close_ev["confidence"] >= 0.65,
          f"group={close_ev['predicted_group']} conf={close_ev['confidence']:.3f} dist={close_ev.get('evidence_distance')}")

    # Custody handover anchored to the same sealed original/grid.
    handover_body = {
        "ref": "GO-ACC-0042", "original": ORIGINAL, "site": SITE, "findspot": GRID,
        "source_seal": SEAL, "custody_receipt": "RCV-ACC-0042",
    }
    st, ho = operator.call("POST", "/handovers", handover_body, allow_status=(201, 409))
    check("custody handover recorded (or already present)", st in (201, 409), f"status={st} {ho}")
    for code in (close_code, far_code, *[f"RUB-BATCH-{i:03d}" for i in range(1, 6)]):
        st, linked = operator.call("POST", f"/rubbings/{code}/handover",
                                   {"transfer_ref": "GO-ACC-0042"}, allow_status=(200, 409))
        check(f"handover attached to {code}", st in (200, 409), f"status={st} {linked}")

    def sign_pair(code: str, tag: str) -> None:
        st_s, ss = operator.call(
            "POST", f"/rubbings/{code}/source-signature",
            {"note_ref": f"NOTE-ACC-SRC-{tag}"}, allow_status=(201, 200),
        )
        check(f"{code}: source desk signature accepted once", st_s in (201, 200) and ss["desk"] == "sender",
              f"status={st_s} {ss}")
        st_r, page = admin.call(
            "POST", f"/rubbings/{code}/provenance",
            {"note_ref": f"NOTE-ACC-RCV-{tag}", "page_ref": f"PAGE-ACC-{tag}"},
            allow_status=(201, 200),
        )
        check(f"{code}: receiving desk countersign + provenance page",
              st_r in (201, 200) and page["page"]["page_ref"] == f"PAGE-ACC-{tag}"
              and page["page"]["source_seal"] == SEAL and len(page["signatures"]) == 2,
              f"status={st_r} {json.dumps(page, ensure_ascii=False)[:240]}")

    sign_pair(close_code, "CLOSE")
    for i in range(1, 6):
        sign_pair(f"RUB-BATCH-{i:03d}", f"B{i:03d}")

    # The count-inflated boundary item must still be refused at both desks by
    # the evidence gate (its LDA group/confidence already pass).
    st_block1, block1 = operator.call(
        "POST", f"/rubbings/{far_code}/source-signature",
        {"note_ref": "NOTE-ACC-SRC-FAR"}, allow_status=(409,),
    )
    check("FAR boundary cannot pass the source desk despite 80 extra copies",
          st_block1 == 409 and "贴近距离" in block1.get("detail", ""),
          f"status={st_block1} detail={block1.get('detail')}")
    st_block2, block2 = admin.call(
        "POST", f"/rubbings/{far_code}/provenance",
        {"note_ref": "NOTE-ACC-RCV-FAR", "page_ref": "PAGE-ACC-FAR"}, allow_status=(409,),
    )
    check("FAR boundary cannot be countersigned at the receiving desk",
          st_block2 == 409 and "贴近距离" in block2.get("detail", ""),
          f"status={st_block2} detail={block2.get('detail')}")
    st_nopage, _ = viewer.call("GET", f"/rubbings/{far_code}/provenance", allow_status=(404,))
    check("FAR boundary has no provenance page", st_nopage == 404, f"status={st_nopage}")

    # ---- Retry the whole supplement batch: effects must happen once --------
    st_replay, replay = operator.call("POST", "/intake/batches", batch_body, allow_status=(200, 201))
    check("batch retry is replayed idempotently (HTTP 200, replayed=true)",
          st_replay == 200 and replay.get("replayed") is True, f"status={st_replay}")

    # Natural-key retry without a batch_ref must add nothing and enqueue nothing new.
    body_no_ref = {k: v for k, v in batch_body.items() if k != "batch_ref"}
    st_nat, nat = operator.call("POST", "/rubbings/batch", body_no_ref, allow_status=(201, 200))
    check("natural-key batch retry inserts zero references/rubbings",
          nat["references"]["inserted"] == 0 and nat["rubbings"]["inserted"] == 0
          and all(j["job_id"] for j in nat["rubbings"]["jobs"]),
          json.dumps({"ref": nat["references"], "rub": {k: v for k, v in nat["rubbings"].items() if k != "jobs"}},
                     ensure_ascii=False))

    # Tray counts via the public descriptor tray endpoint must be stable.
    _, tray = viewer.call("GET", f"/descriptors/{SITE}")
    records = tray["records"]
    linked_ring = [r for r in records if r.get("original") == ORIGINAL]
    check("reference tray stable after retries: 128 records, 88 linked to STAMP-N7",
          len(records) == 128 and len(linked_ring) == 88,
          f"total={len(records)} linked={len(linked_ring)}")

    # Signed page and signatures must survive the batch retry and sign replays.
    _, page_after = viewer.call("GET", f"/rubbings/{close_code}/provenance")
    sigs = page_after["signatures"]
    check("hero provenance page retained after batch retry",
          page_after["page"]["page_ref"] == "PAGE-ACC-CLOSE"
          and page_after["page"]["source_seal"] == SEAL
          and len(page_after["page"]["descriptor_digest"]) == 64,
          json.dumps(page_after["page"], ensure_ascii=False))
    check("both signatures retained with distinct desks/actors",
          sorted((s["desk"], s["user_name"]) for s in sigs) == [("receiver", ADMIN_USER), ("sender", OPERATOR_USER)]
          and len({s["note_ref"] for s in sigs}) == 2,
          json.dumps(sigs, ensure_ascii=False))

    st_rs, rs = operator.call("POST", f"/rubbings/{close_code}/source-signature",
                              {"note_ref": "NOTE-ACC-SRC-CLOSE"}, allow_status=(201, 200))
    check("source sign retry returns the original signature (no duplicate)",
          rs["desk"] == "sender" and rs["note_ref"] == "NOTE-ACC-SRC-CLOSE", f"status={st_rs}")
    st_rr, rr = admin.call("POST", f"/rubbings/{close_code}/provenance",
                           {"note_ref": "NOTE-ACC-RCV-CLOSE", "page_ref": "PAGE-ACC-CLOSE"},
                           allow_status=(201, 200))
    check("receive sign retry replays the finalized page",
          rr["page"]["page_ref"] == "PAGE-ACC-CLOSE" and len(rr["signatures"]) == 2, f"status={st_rr}")
    _, page_final = viewer.call("GET", f"/rubbings/{close_code}/provenance")
    check("after sign retries still exactly one page and two signatures",
          len(page_final["signatures"]) == 2, f"signatures={len(page_final['signatures'])}")

    # The far item remains blocked after all retries.
    st_far_retry, _ = operator.call("POST", f"/rubbings/{far_code}/source-signature",
                                    {"note_ref": "NOTE-ACC-SRC-FAR2"}, allow_status=(409,))
    check("FAR boundary still unsignable after retries", st_far_retry == 409, f"status={st_far_retry}")

    # Viewer can read the signed dossier's full evidence trail by original rubbing.
    _, close_read = viewer.call("GET", f"/rubbings/{close_code}")
    check("close rubbing readback still names used original/seal and clear status",
          close_read["used_original"] == ORIGINAL and close_read["used_source_seal"] == SEAL
          and close_read["verification"]["close_enough"] is True,
          close_read["verification"].get("status", ""))

    print(f"\n== {checks - len(failures)}/{checks} checks passed")
    if failures:
        print("FAILURES:")
        for f in failures:
            print(" -", f)
        return 1
    print("ACCEPTANCE SCENARIO PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
