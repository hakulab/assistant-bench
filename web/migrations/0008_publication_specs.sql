ALTER TABLE publications ADD COLUMN system_specs TEXT NOT NULL DEFAULT '{}'
    CHECK (json_valid(system_specs));
