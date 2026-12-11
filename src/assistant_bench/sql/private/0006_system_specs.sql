ALTER TABLE collections ADD COLUMN system_specs_json TEXT NOT NULL DEFAULT '{}'
    CHECK (json_valid(system_specs_json));

CREATE TRIGGER collections_keep_system_specs BEFORE UPDATE OF system_specs_json ON collections
WHEN NEW.system_specs_json IS NOT OLD.system_specs_json
BEGIN
    SELECT RAISE(ABORT, 'Collection identity is immutable');
END;

ALTER TABLE vote_snapshot_stores ADD COLUMN system_specs_json TEXT NOT NULL DEFAULT '{}'
    CHECK (json_valid(system_specs_json));
