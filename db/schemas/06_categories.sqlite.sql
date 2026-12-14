CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES categories(id) ON DELETE RESTRICT,
    is_transfer INTEGER NOT NULL DEFAULT 0,
    UNIQUE(parent_id, name)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_categories_root_name
    ON categories(name)
    WHERE parent_id IS NULL;

CREATE INDEX IF NOT EXISTS idx_categories_parent_id
    ON categories(parent_id);
