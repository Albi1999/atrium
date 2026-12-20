"""The local knowledge base: folder registry, incremental indexing and semantic search.

Embeddings live in SQLite as float32 blobs. At query time they are loaded once into a
NumPy matrix and searched with a single matrix-vector product (cosine similarity on
normalized vectors). This is exact search and comfortably handles the tens of thousands
of chunks a personal folder set produces, with no native vector database to install.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from atrium.config import Settings
from atrium.db import Database
from atrium.rag.chunking import chunk_text
from atrium.rag.embeddings import EmbedFn
from atrium.rag.loaders import IGNORED_DIRS, extract_text, is_supported

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SearchHit:
    path: str
    text: str
    score: float


class KnowledgeBase:
    def __init__(self, db: Database, settings: Settings, embed: EmbedFn) -> None:
        self._db = db
        self._settings = settings
        self._embed = embed
        self._matrix: np.ndarray | None = None
        self._chunk_ids: np.ndarray | None = None
        self._index_lock = asyncio.Lock()

    # ------------------------------------------------------------------ folders
    def list_folders(self) -> list[dict]:
        return self._db.query("SELECT * FROM folders ORDER BY created_at")

    def add_folder(self, path: str) -> dict:
        folder = Path(path).expanduser().resolve()
        if not folder.is_dir():
            raise ValueError(f"Not a directory: {folder}")
        existing = self._db.query_one("SELECT * FROM folders WHERE path = ?", (str(folder),))
        if existing:
            return existing
        folder_id = self._db.execute("INSERT INTO folders (path) VALUES (?)", (str(folder),))
        return self._db.query_one("SELECT * FROM folders WHERE id = ?", (folder_id,)) or {}

    def remove_folder(self, folder_id: int) -> None:
        self._db.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
        self._invalidate()

    def roots(self) -> list[Path]:
        return [Path(row["path"]) for row in self.list_folders()]

    def resolve_inside_roots(self, path: str) -> Path:
        """Resolve ``path`` and ensure it lies inside an indexed folder.

        This is the single security boundary for every file tool: the agents can never
        read outside the folders the user explicitly added.
        """
        candidate = Path(path).expanduser()
        roots = self.roots()
        if not candidate.is_absolute() and len(roots) == 1:
            candidate = roots[0] / candidate
        resolved = candidate.resolve()
        for root in roots:
            if resolved == root or root in resolved.parents:
                return resolved
        raise PermissionError(f"{path} is outside the folders indexed in Atrium")

    # ----------------------------------------------------------------- indexing
    async def index_folder(self, folder_id: int) -> None:
        """Incrementally (re)index a folder: only new or modified files are embedded."""
        async with self._index_lock:
            folder = self._db.query_one("SELECT * FROM folders WHERE id = ?", (folder_id,))
            if not folder:
                return
            self._set_status(folder_id, "indexing")
            try:
                await self._index(folder_id, Path(folder["path"]))
            except Exception as exc:
                logger.exception("Indexing failed for %s", folder["path"])
                self._set_status(folder_id, "error", error=str(exc))
            finally:
                self._invalidate()

    async def index_all(self) -> None:
        for folder in self.list_folders():
            await self.index_folder(folder["id"])

    async def _index(self, folder_id: int, root: Path) -> None:
        max_bytes = int(self._settings.rag_max_file_mb * 1024 * 1024)
        files = await asyncio.to_thread(self._scan, root, max_bytes)
        known = {
            row["path"]: row
            for row in self._db.query(
                "SELECT id, path, mtime FROM documents WHERE folder_id = ?", (folder_id,)
            )
        }

        # Forget files that were deleted from disk.
        current_paths = {str(path) for path, _, _ in files}
        for stale in set(known) - current_paths:
            self._db.execute("DELETE FROM documents WHERE id = ?", (known[stale]["id"],))

        for path, mtime, size in files:
            previous = known.get(str(path))
            if previous and previous["mtime"] == mtime:
                continue
            text = await asyncio.to_thread(extract_text, path)
            chunks = chunk_text(
                text, self._settings.rag_chunk_size, self._settings.rag_chunk_overlap
            )
            vectors = await self._embed([f"{path.name}\n{c}" for c in chunks]) if chunks else None
            with self._db.transaction() as conn:
                if previous:
                    conn.execute("DELETE FROM documents WHERE id = ?", (previous["id"],))
                doc_id = conn.execute(
                    "INSERT INTO documents (folder_id, path, mtime, size) VALUES (?, ?, ?, ?)",
                    (folder_id, str(path), mtime, size),
                ).lastrowid
                if vectors is not None:
                    conn.executemany(
                        "INSERT INTO chunks (document_id, ordinal, text, embedding) "
                        "VALUES (?, ?, ?, ?)",
                        [
                            (doc_id, i, c, v.tobytes())
                            for i, (c, v) in enumerate(zip(chunks, vectors, strict=True))
                        ],
                    )

        stats = self._db.query_one(
            "SELECT COUNT(DISTINCT d.id) AS files, COUNT(c.id) AS chunks FROM documents d "
            "LEFT JOIN chunks c ON c.document_id = d.id WHERE d.folder_id = ?",
            (folder_id,),
        ) or {"files": 0, "chunks": 0}
        self._db.execute(
            "UPDATE folders SET status = 'ready', error = NULL, file_count = ?, chunk_count = ?, "
            "indexed_at = ? WHERE id = ?",
            (stats["files"], stats["chunks"], datetime.now(UTC).isoformat(), folder_id),
        )

    @staticmethod
    def _scan(root: Path, max_bytes: int) -> list[tuple[Path, float, int]]:
        found: list[tuple[Path, float, int]] = []
        for path in root.rglob("*"):
            if any(
                part in IGNORED_DIRS or part.startswith(".")
                for part in path.relative_to(root).parts[:-1]
            ):
                continue
            if not path.is_file() or path.name.startswith(".") or not is_supported(path):
                continue
            stat = path.stat()
            if 0 < stat.st_size <= max_bytes:
                found.append((path, stat.st_mtime, stat.st_size))
        return found

    def _set_status(self, folder_id: int, status: str, error: str | None = None) -> None:
        self._db.execute(
            "UPDATE folders SET status = ?, error = ? WHERE id = ?", (status, error, folder_id)
        )

    # ------------------------------------------------------------------- search
    def _invalidate(self) -> None:
        self._matrix = None
        self._chunk_ids = None

    def _load_matrix(self) -> tuple[np.ndarray, np.ndarray]:
        if self._matrix is None or self._chunk_ids is None:
            rows = self._db.query("SELECT id, embedding FROM chunks")
            if rows:
                self._chunk_ids = np.array([r["id"] for r in rows], dtype=np.int64)
                self._matrix = np.vstack(
                    [np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]
                )
            else:
                self._chunk_ids = np.zeros(0, dtype=np.int64)
                self._matrix = np.zeros((0, 0), dtype=np.float32)
        return self._matrix, self._chunk_ids

    async def search(self, query: str, top_k: int | None = None) -> list[SearchHit]:
        matrix, ids = await asyncio.to_thread(self._load_matrix)
        if not len(ids):
            return []
        query_vector = (await self._embed([query]))[0]
        scores = matrix @ query_vector
        k = min(top_k or self._settings.rag_top_k, len(ids))
        best = np.argpartition(-scores, k - 1)[:k]
        best = best[np.argsort(-scores[best])]
        hits: list[SearchHit] = []
        for index in best:
            row = self._db.query_one(
                "SELECT c.text, d.path FROM chunks c JOIN documents d ON d.id = c.document_id "
                "WHERE c.id = ?",
                (int(ids[index]),),
            )
            if row:
                hits.append(
                    SearchHit(path=row["path"], text=row["text"], score=float(scores[index]))
                )
        return hits

    def recently_modified(self, since: datetime, limit: int = 20) -> list[dict]:
        return self._db.query(
            "SELECT path, mtime FROM documents WHERE mtime >= ? ORDER BY mtime DESC LIMIT ?",
            (since.timestamp(), limit),
        )
