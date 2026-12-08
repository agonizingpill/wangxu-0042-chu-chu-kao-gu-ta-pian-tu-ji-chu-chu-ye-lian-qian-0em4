-- Ring-original supplement batches, evidence closeness and idempotent intake.
-- 040: the same ring original may receive many supplementary reference marks;
-- reference copy count must never relax the evidence gate for boundary rubbings.

-- Measured graphic descriptors of the sealed original itself (used for the
-- count-independent closeness check when reading a rubbing back by original).
ALTER TABLE source_imprints
    ADD COLUMN strokes integer CHECK (strokes IS NULL OR (strokes >= 1 AND strokes <= 60)),
    ADD COLUMN roundness double precision CHECK (roundness IS NULL OR (roundness BETWEEN 0 AND 1)),
    ADD COLUMN spacing_mm double precision CHECK (spacing_mm IS NULL OR (spacing_mm > 0 AND spacing_mm <= 200)),
    ADD COLUMN forks integer CHECK (forks IS NULL OR (forks >= 0 AND forks <= 24));

-- Link each reference mark to the specific original seal it was registered for.
-- NULL keeps the historical per-site tray records valid.
ALTER TABLE known_mark_descriptors
    ADD COLUMN original text REFERENCES source_imprints(code);
CREATE INDEX known_mark_descriptors_original_idx ON known_mark_descriptors(site, original);

-- Per-item registration clock (set when the dossier is accepted) so the
-- registration -> discriminable readback percentile can be measured.
ALTER TABLE rubbing_dossiers
    ADD COLUMN registered_at timestamptz NOT NULL DEFAULT now(),
    ADD COLUMN batch_ref text;
CREATE INDEX rubbing_dossiers_batch_idx ON rubbing_dossiers(batch_ref);

-- Evidence verdict persisted with the discrimination result: distance to the
-- used original, whether it is close enough, and the human-readable reason a
-- boundary item is held for verification.
ALTER TABLE provenance_predictions
    ADD COLUMN evidence_distance double precision CHECK (evidence_distance IS NULL OR evidence_distance >= 0),
    ADD COLUMN evidence_close boolean,
    ADD COLUMN reason_code text,
    ADD COLUMN verify_reason text,
    ADD COLUMN resolved_at timestamptz NOT NULL DEFAULT now();

-- Idempotent batch intake ledger. Retrying the same batch_ref replays the
-- recorded outcome instead of inserting reference copies or jobs twice.
CREATE TABLE registration_batches (
    batch_ref text PRIMARY KEY,
    kind text NOT NULL DEFAULT 'intake_batch' CHECK (kind IN ('intake_batch', 'reference_batch')),
    payload_digest char(64) NOT NULL,
    reference_count integer NOT NULL DEFAULT 0 CHECK (reference_count >= 0),
    rubbing_count integer NOT NULL DEFAULT 0 CHECK (rubbing_count >= 0),
    inserted_references integer NOT NULL DEFAULT 0 CHECK (inserted_references >= 0),
    inserted_rubbings integer NOT NULL DEFAULT 0 CHECK (inserted_rubbings >= 0),
    status text NOT NULL DEFAULT 'accepted' CHECK (status IN ('accepted', 'replayed')),
    result jsonb NOT NULL DEFAULT '{}'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    replayed_at timestamptz
);

-- Backfill the seeded originals with their canonical measured descriptors.
UPDATE source_imprints SET strokes = 13, roundness = 0.84, spacing_mm = 6.3, forks = 1
    WHERE code = 'STAMP-N7' AND strokes IS NULL;
UPDATE source_imprints SET strokes = 7, roundness = 0.26, spacing_mm = 3.0, forks = 4
    WHERE code = 'STAMP-S9' AND strokes IS NULL;

-- Link the historical North-bank ring tray to STAMP-N7 (the ring original at
-- SITE-N12 / GRID-C7).
UPDATE known_mark_descriptors SET original = 'STAMP-N7'
    WHERE site = 'SITE-N12' AND mark_group = 'ring' AND original IS NULL;
