DROP TABLE IF EXISTS todos;
CREATE TABLE todos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
INSERT INTO todos (title, done, created_at) VALUES
    ('Buy milk', 0, '2026-01-01T09:00:00+00:00'),
    ('Pay rent', 1, '2026-01-02T09:00:00+00:00');
