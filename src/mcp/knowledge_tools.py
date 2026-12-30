import json
import sqlite3
from pathlib import Path

from mcp.memory_tools import MEMORY_PATH
from mcp.notes_tools import NOTES_PATH
from mcp.registry import McpRegistry
from security.guard import SecurityGuard

KNOWLEDGE_DB_PATH = Path.home() / ".config" / "xiaozhi-cardputer" / "knowledge.db"
_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv", ".cache"}
_ALLOWED_EXTS = {".md", ".txt", ".py", ".json", ".yaml", ".yml", ".toml", ".sh", ".rst"}


def _open_db(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS docs_fts USING fts5(source, title, body, tokenize='unicode61')"
    )
    return conn


def _upsert_doc(conn: sqlite3.Connection, source: str, title: str, body: str) -> None:
    conn.execute("DELETE FROM docs_fts WHERE source = ?", (source,))
    conn.execute("INSERT INTO docs_fts (source, title, body) VALUES (?, ?, ?)", (source, title, body))


def register_knowledge_tools(registry: McpRegistry, guard: SecurityGuard) -> None:
    def knowledge_ops(action: str, query: str = "", folder: str = "", limit: int = 8) -> str:
        if action == "index_notes":
            count = 0
            with _open_db(KNOWLEDGE_DB_PATH) as conn:
                if MEMORY_PATH.is_file():
                    try:
                        mem = json.loads(MEMORY_PATH.read_text(encoding="utf-8"))
                        if isinstance(mem, dict):
                            for k, v in mem.items():
                                val = (v or {}).get("value", "") if isinstance(v, dict) else str(v)
                                _upsert_doc(conn, f"memory:{k}", k, str(val))
                                count += 1
                    except Exception:
                        pass
                if NOTES_PATH.is_file():
                    try:
                        notes = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
                        if isinstance(notes, list):
                            for n in notes:
                                if not isinstance(n, dict):
                                    continue
                                nid = str(n.get("id") or n.get("created_at") or count)
                                title = str(n.get("title") or n.get("tag") or f"Not {nid}")
                                body = str(n.get("text") or n.get("content") or "")
                                if body:
                                    _upsert_doc(conn, f"note:{nid}", title, body)
                                    count += 1
                    except Exception:
                        pass
                conn.commit()
            return f"Hafıza ve notlar FTS5 bilgi tabanına indekslendi ({count} kayıt)."

        if action == "index_folder":
            if not folder.strip():
                return "Hata: 'folder' belirtilmelidir."
            root = guard.check_path(folder)
            if not root.is_dir():
                return f"Klasör bulunamadı: {root}"
            count = 0
            with _open_db(KNOWLEDGE_DB_PATH) as conn:
                for p in root.rglob("*"):
                    if any(part in _SKIP_DIRS for part in p.parts):
                        continue
                    if not p.is_file() or p.suffix.lower() not in _ALLOWED_EXTS:
                        continue
                    try:
                        if p.stat().st_size > 262_144:
                            continue
                        txt = p.read_text(encoding="utf-8", errors="replace")
                        _upsert_doc(conn, f"file:{p}", p.name, txt)
                        count += 1
                    except Exception:
                        continue
                    if count >= 400:
                        break
                conn.commit()
            return f"Klasör indekslendi ({count} dosya): {root}"

        if action == "search":
            q = query.strip()
            if not q:
                return "Hata: 'query' boş olamaz."
            lim = max(1, min(20, int(limit)))
            with _open_db(KNOWLEDGE_DB_PATH) as conn:
                rows = []
                fts_q = " OR ".join(f'"{tok}"' for tok in q.replace('"', " ").split() if len(tok) >= 2)
                if fts_q:
                    try:
                        rows = conn.execute(
                            "SELECT source, title, snippet(docs_fts, 2, '[', ']', '...', 18) "
                            "FROM docs_fts WHERE docs_fts MATCH ? ORDER BY bm25(docs_fts) LIMIT ?",
                            (fts_q, lim),
                        ).fetchall()
                    except sqlite3.OperationalError:
                        rows = []
                if not rows:
                    like = f"%{q}%"
                    rows = conn.execute(
                        "SELECT source, title, substr(body, 1, 180) FROM docs_fts "
                        "WHERE title LIKE ? OR body LIKE ? LIMIT ?",
                        (like, like, lim),
                    ).fetchall()
            if not rows:
                return f"Bilgi tabanında '{q}' ile eşleşen kayıt bulunamadı."
            return "\n".join(f"- [{src}] {title}: {snip.replace(chr(10), ' ')}" for src, title, snip in rows)

        if action == "stats":
            if not KNOWLEDGE_DB_PATH.exists():
                return "Bilgi tabanı henüz oluşturulmadı (index_notes veya index_folder çalıştırın)."
            with _open_db(KNOWLEDGE_DB_PATH) as conn:
                total = conn.execute("SELECT count(*) FROM docs_fts").fetchone()[0]
            size_kb = KNOWLEDGE_DB_PATH.stat().st_size / 1024.0
            return f"Bilgi tabanı: {total} kayıt, {size_kb:.1f} KB ({KNOWLEDGE_DB_PATH})"

        if action == "clear":
            with _open_db(KNOWLEDGE_DB_PATH) as conn:
                conn.execute("DELETE FROM docs_fts")
                conn.commit()
            return "Bilgi tabanı temizlendi."

        return f"Desteklenmeyen knowledge_ops eylemi: {action}"

    registry.register(
        "knowledge_ops",
        "Yerel SQLite FTS5 bilgi tabanında notları, hafızayı ve proje dosyalarını indeksler ve hızlı tam-metin arama yapar.",
        {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["index_notes", "index_folder", "search", "stats", "clear"]},
                "query": {"type": "string"},
                "folder": {"type": "string"},
                "limit": {"type": "integer"},
            },
            "required": ["action"],
        },
        knowledge_ops,
    )
