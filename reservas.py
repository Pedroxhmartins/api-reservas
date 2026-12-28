"""API local de reservas. Execute com python reservas.py."""
import json
import re
import sqlite3
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

KEY = re.compile(r"[A-Za-z0-9_-]{1,64}")


def initialize(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS stock(
                sku TEXT PRIMARY KEY, available INTEGER NOT NULL CHECK(available >= 0)
            );
            CREATE TABLE IF NOT EXISTS reservations(
                id TEXT PRIMARY KEY, sku TEXT REFERENCES stock(sku),
                quantity INTEGER NOT NULL CHECK(quantity > 0),
                status TEXT NOT NULL CHECK(status IN ('active','cancelled'))
            );
            INSERT OR IGNORE INTO stock VALUES ('KIT-01',10), ('CABO-02',4);
        """)


def handle(path, method, url, data=None):
    if method == "POST" and url == "/reservas":
        if not isinstance(data, dict) or set(data) != {"id", "sku", "quantity"}:
            return 400, {"error": "expected id, sku and quantity"}
        if any(not isinstance(data[k], str) or not KEY.fullmatch(data[k])
               for k in ("id", "sku")):
            return 400, {"error": "invalid id or sku"}
        qty = data["quantity"]
        if type(qty) is not int or not 1 <= qty <= 1_000_000:
            return 400, {"error": "invalid quantity"}
        key = data["id"]
    elif method in ("GET", "DELETE") and url.startswith("/reservas/"):
        key = url.removeprefix("/reservas/")
        if not KEY.fullmatch(key):
            return 400, {"error": "invalid id"}
    elif method == "GET" and url == "/estoque":
        with closing(sqlite3.connect(path)) as db:
            return 200, dict(db.execute("SELECT sku, available FROM stock ORDER BY sku"))
    else:
        return 404, {"error": "unknown route"}

    with closing(sqlite3.connect(path)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        # Serialize writers before reading a possibly reused reservation ID.
        if method != "GET":
            db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT * FROM reservations WHERE id=?", (key,)).fetchone()
        if method == "POST":
            if old:
                if old["sku"] != data["sku"] or old["quantity"] != qty:
                    return 409, {"error": "id already used for another request"}
                return 200, dict(old)
            change = db.execute("""
                UPDATE stock SET available=available-?
                WHERE sku=? AND available>=?
            """, (qty, data["sku"], qty))
            if not change.rowcount:
                if not db.execute("SELECT 1 FROM stock WHERE sku=?", (data["sku"],)).fetchone():
                    return 404, {"error": "unknown sku"}
                return 409, {"error": "insufficient stock"}
            db.execute("INSERT INTO reservations VALUES (?, ?, ?, 'active')",
                       (key, data["sku"], qty))
            return 201, dict(data, status="active")
        if not old:
            return 404, {"error": "unknown reservation"}
        if method == "DELETE" and old["status"] == "active":
            db.execute("UPDATE reservations SET status='cancelled' WHERE id=?", (key,))
            db.execute("UPDATE stock SET available=available+? WHERE sku=?",
                       (old["quantity"], old["sku"]))
            return 200, dict(old, status="cancelled")
        return 200, dict(old)


class Handler(BaseHTTPRequestHandler):
    def dispatch(self):
        try:
            data = None
            if self.command == "POST":
                length = int(self.headers.get("Content-Length", 0))
                if not 1 <= length <= 4096:
                    raise ValueError
                data = json.loads(self.rfile.read(length).decode("utf-8"))
            code, result = handle(self.server.db_path, self.command,
                                  urlsplit(self.path).path, data)
        except (ValueError, RecursionError):
            code, result = 400, {"error": "invalid request"}
        except sqlite3.OperationalError:
            code, result = 503, {"error": "database unavailable"}
        body = json.dumps(result).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_DELETE = dispatch


if __name__ == "__main__":
    initialize("stock.db")
    with ThreadingHTTPServer(("127.0.0.1", 8080), Handler) as server:
        server.db_path = "stock.db"
        print("http://127.0.0.1:8080/estoque")
        server.serve_forever()
