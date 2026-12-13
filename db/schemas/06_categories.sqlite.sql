CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    is_transfer INTEGER NOT NULL DEFAULT 0  -- 1 for internal transfers / CC payments so they don't inflate spending
);