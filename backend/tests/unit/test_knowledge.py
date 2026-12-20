from pathlib import Path

import pytest

from atrium.rag.knowledge import KnowledgeBase
from atrium.tools.files import build_file_tools


async def test_index_skips_ignored_and_unsupported_files(
    knowledge: KnowledgeBase, docs_folder: Path
) -> None:
    folder = knowledge.add_folder(str(docs_folder))
    await knowledge.index_folder(folder["id"])

    [stored] = knowledge.list_folders()
    assert stored["status"] == "ready"
    assert stored["file_count"] == 2  # acme.md + recipes.txt; node_modules and .png skipped
    assert stored["chunk_count"] >= 2


async def test_search_ranks_relevant_document_first(
    knowledge: KnowledgeBase, docs_folder: Path
) -> None:
    folder = knowledge.add_folder(str(docs_folder))
    await knowledge.index_folder(folder["id"])

    hits = await knowledge.search("ACME kickoff budget")
    assert hits[0].path.endswith("acme.md")
    assert "40k" in hits[0].text


async def test_reindex_picks_up_changes_and_deletions(
    knowledge: KnowledgeBase, docs_folder: Path
) -> None:
    folder = knowledge.add_folder(str(docs_folder))
    await knowledge.index_folder(folder["id"])

    (docs_folder / "recipes.txt").unlink()
    (docs_folder / "travel.md").write_text("Flight to Lisbon on Friday at 9:40.", encoding="utf-8")
    await knowledge.index_folder(folder["id"])

    paths = {hit.path for hit in await knowledge.search("anything", top_k=10)}
    assert not any(p.endswith("recipes.txt") for p in paths)
    assert any(p.endswith("travel.md") for p in paths)


def test_add_folder_rejects_missing_directory(knowledge: KnowledgeBase, tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        knowledge.add_folder(str(tmp_path / "missing"))


def test_paths_outside_indexed_folders_are_refused(
    knowledge: KnowledgeBase, docs_folder: Path, tmp_path: Path
) -> None:
    knowledge.add_folder(str(docs_folder))
    secret = tmp_path / "secret.txt"
    secret.write_text("private", encoding="utf-8")

    assert knowledge.resolve_inside_roots(str(docs_folder / "recipes.txt")).name == "recipes.txt"
    with pytest.raises(PermissionError):
        knowledge.resolve_inside_roots(str(secret))
    with pytest.raises(PermissionError):
        knowledge.resolve_inside_roots(str(docs_folder / ".." / "secret.txt"))


async def test_file_tools(knowledge: KnowledgeBase, docs_folder: Path) -> None:
    folder = knowledge.add_folder(str(docs_folder))
    await knowledge.index_folder(folder["id"])
    tools = {tool.__name__: tool for tool in build_file_tools(knowledge)}

    found = await tools["search_knowledge"]("carbonara ingredients")
    assert found["results"][0]["path"].endswith("recipes.txt")

    listing = tools["list_directory"](str(docs_folder))
    names = {entry["name"] for entry in listing["entries"]}
    assert names == {"projects", "recipes.txt", "image.png"}

    content = tools["read_file"](str(docs_folder / "projects" / "acme.md"))
    assert "Budget approved" in content["text"]

    matches = tools["find_files"]("*.md")["matches"]
    assert [Path(m).name for m in matches] == ["acme.md"]
