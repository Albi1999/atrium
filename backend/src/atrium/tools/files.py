"""Read-only file tools for the files agent.

Every tool goes through :meth:`KnowledgeBase.resolve_inside_roots`, so the agent can only
see folders the user explicitly added in the UI. Nothing here can write or delete.
"""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Callable
from pathlib import Path

from atrium.rag.knowledge import KnowledgeBase
from atrium.rag.loaders import IGNORED_DIRS, extract_text

MAX_READ_CHARS = 20_000
MAX_LISTED = 200


def build_file_tools(kb: KnowledgeBase) -> list[Callable]:
    async def search_knowledge(query: str) -> dict:
        """Semantic search over the content of the user's indexed local files.

        Use this first for any question about the user's documents, notes or code.

        Args:
            query: A natural-language description of the information you need.

        Returns:
            The most relevant passages, each with its file path and a relevance score.
        """
        hits = await kb.search(query)
        if not hits:
            return {"results": [], "note": "No indexed content matched. Folders may be empty."}
        return {
            "results": [{"path": h.path, "score": round(h.score, 3), "text": h.text} for h in hits]
        }

    def list_indexed_folders() -> dict:
        """List the local folders the user has shared with Atrium.

        Returns:
            Each folder with its path, indexing status and number of files.
        """
        return {
            "folders": [
                {"path": f["path"], "status": f["status"], "files": f["file_count"]}
                for f in kb.list_folders()
            ]
        }

    def list_directory(path: str) -> dict:
        """List files and sub-folders of a directory inside the indexed folders.

        Args:
            path: Absolute path of a directory inside one of the indexed folders.

        Returns:
            The directory entries with their type and size in bytes.
        """
        directory = kb.resolve_inside_roots(path)
        if not directory.is_dir():
            return {"error": f"{path} is not a directory"}
        entries = []
        for entry in sorted(directory.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if entry.name.startswith(".") or entry.name in IGNORED_DIRS:
                continue
            entries.append(
                {
                    "name": entry.name,
                    "type": "dir" if entry.is_dir() else "file",
                    "size": entry.stat().st_size if entry.is_file() else None,
                }
            )
            if len(entries) >= MAX_LISTED:
                break
        return {"path": str(directory), "entries": entries}

    def read_file(path: str) -> dict:
        """Read the full text of a single file (PDF, DOCX, text or code).

        Use it when a search result looks relevant and you need more context, or when the
        user names a specific file.

        Args:
            path: Absolute path of a file inside one of the indexed folders.

        Returns:
            The file text, truncated if it is very long.
        """
        file_path = kb.resolve_inside_roots(path)
        if not file_path.is_file():
            return {"error": f"{path} is not a file"}
        text = extract_text(file_path)
        truncated = len(text) > MAX_READ_CHARS
        return {"path": str(file_path), "text": text[:MAX_READ_CHARS], "truncated": truncated}

    def find_files(pattern: str) -> dict:
        """Find files by name across all indexed folders.

        Args:
            pattern: A glob pattern matched against file names, e.g. "*invoice*.pdf".

        Returns:
            Matching file paths (at most 200).
        """
        matches: list[str] = []
        for root in kb.roots():
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = [
                    d for d in dirnames if d not in IGNORED_DIRS and not d.startswith(".")
                ]
                matches.extend(
                    str(Path(dirpath) / name)
                    for name in filenames
                    if fnmatch.fnmatch(name.lower(), pattern.lower())
                )
                if len(matches) >= MAX_LISTED:
                    return {"matches": matches[:MAX_LISTED], "truncated": True}
        return {"matches": matches, "truncated": False}

    return [search_knowledge, list_indexed_folders, list_directory, read_file, find_files]
