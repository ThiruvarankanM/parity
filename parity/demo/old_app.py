import json
import re
import sqlite3
import sys
import uuid
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB = sys.argv[2]


def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn


def product(row):
    return {"id": row["id"], "name": row["name"], "price": row["price"],
            "in_stock": row["stock"] > 0}


class Shop(BaseHTTPRequestHandler):
    def send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/products":
            rows = db().execute("SELECT * FROM products ORDER BY id").fetchall()
            return self.send(200, [product(r) for r in rows])
        if m := re.fullmatch(r"/products/(\d+)", self.path):
            row = db().execute("SELECT * FROM products WHERE id = ?", (m[1],)).fetchone()
            return self.send(200, product(row)) if row else self.send(404, {"error": "not found"})
        if m := re.fullmatch(r"/carts/([\w-]+)", self.path):
            row = db().execute("SELECT * FROM carts WHERE id = ?", (m[1],)).fetchone()
            if not row:
                return self.send(404, {"error": "not found"})
            return self.send(200, {"id": row["id"], "items": json.loads(row["items"]),
                                   "total": row["total"], "created_at": row["created_at"]})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/carts":
            return self.send(404, {"error": "not found"})
        items = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["items"]
        conn = db()
        total = 0.0
        for item in items:
            row = conn.execute("SELECT price FROM products WHERE id = ?", (item["id"],)).fetchone()
            if not row:
                return self.send(400, {"error": f"unknown product {item['id']}"})
            total += row["price"] * item["qty"]
        cart = {"id": str(uuid.uuid4()), "items": items, "total": round(total, 2),
                "created_at": datetime.now(UTC).isoformat()}
        conn.execute("INSERT INTO carts VALUES (?, ?, ?, ?)",
                     (cart["id"], json.dumps(items), cart["total"], cart["created_at"]))
        conn.commit()
        self.send(201, cart)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Shop).serve_forever()
