DROP TABLE IF EXISTS carts;
DROP TABLE IF EXISTS products;
CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT NOT NULL, price REAL NOT NULL, stock INTEGER NOT NULL);
CREATE TABLE carts (id TEXT PRIMARY KEY, items TEXT NOT NULL, total REAL NOT NULL, created_at TEXT NOT NULL);
INSERT INTO products VALUES (1, 'Keyboard', 49.99, 12), (2, 'Mouse', 19.99, 0), (3, 'Monitor', 189.9, 4), (4, 'Cable', 0.1, 300);
