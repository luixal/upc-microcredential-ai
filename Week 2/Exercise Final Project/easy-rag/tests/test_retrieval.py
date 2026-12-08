from pathlib import Path

from app.config import Settings
from app.services.agents import AgentStore
from app.services.retrieval import (
    format_context,
    retrieve,
    sources_event,
)
from app.services.vectors import VectorStore
from fakes import FakeEmbedder

MODEL = "fake-embed"
ROBOT = "Robotland builds friendly robots. The CEO is Ada Lovelace."
RECIPE = "Pancakes need flour, milk and eggs."


def setup(tmp_path: Path, *, threshold: float = 0.3, top_k: int = 4):
    settings = Settings(_env_file=None, data_dir=tmp_path)
    store = AgentStore(tmp_path)
    vectors = VectorStore(settings, FakeEmbedder())
    agent = store.create(
        "Bot",
        "System.",
        "C:{context} Q:{user_input}",
        chunk_strategy="chars",
        chunk_size=100,
        chunk_overlap=10,
        top_k=top_k,
        threshold=threshold,
        embed_model=MODEL,
    )
    return settings, store, vectors, agent


def add_document(store: AgentStore, agent, title: str, text: str, filename: str):
    return store.add_document(
        agent.id,
        filename=filename,
        title=title,
        doc_url=f"/static/{filename}",
        md_url=f"/static/{filename}.md",
        size_bytes=len(text),
        markdown_chars=len(text),
        chunk_count=1,
        chunking_strategy="chars",
        chunking_params="size=100",
        embed_model=MODEL,
    )


def add_chunk(vectors: VectorStore, agent, document, text: str, number: int = 0):
    collection = vectors.open_collection(agent.id, MODEL)
    vectors.add_chunk(
        collection, text, {"source": document.id, "chunk_number": number}
    )


def test_selects_the_chunks_above_the_threshold(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path)
    document = add_document(store, agent, "Robotland", ROBOT, "robots.md")
    add_chunk(vectors, agent, document, ROBOT)

    result = retrieve(
        settings, vectors, store, agent, "Robotland builds friendly robots CEO Ada"
    )

    assert result.refused is False
    assert len(result.chunks) == 1
    chunk = result.chunks[0]
    assert chunk.n == 1
    assert chunk.document_id == document.id
    assert chunk.title == "Robotland"
    assert chunk.filename == "robots.md"
    assert chunk.doc_url == "/static/robots.md"
    assert chunk.md_url == "/static/robots.md.md"
    assert chunk.chunk_number == 0
    assert chunk.similarity > 0.3
    assert chunk.text == ROBOT
    assert result.closest == chunk
    assert result.top_k == 4
    assert result.threshold == 0.3


def test_unrelated_questions_are_refused_with_the_closest_hit(
    tmp_path: Path,
) -> None:
    settings, store, vectors, agent = setup(tmp_path)
    document = add_document(store, agent, "Robotland", ROBOT, "robots.md")
    add_chunk(vectors, agent, document, ROBOT)

    result = retrieve(settings, vectors, store, agent, "a pancake recipe")

    assert result.refused is True
    assert result.chunks == []
    assert result.closest is not None
    assert result.closest.title == "Robotland"


def test_only_the_matching_document_is_returned(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path)
    robots = add_document(store, agent, "Robotland", ROBOT, "robots.md")
    pancakes = add_document(store, agent, "Pancakes", RECIPE, "recipes.md")
    add_chunk(vectors, agent, robots, ROBOT)
    add_chunk(vectors, agent, pancakes, RECIPE)

    result = retrieve(settings, vectors, store, agent, "Robotland CEO Ada Lovelace")

    assert [chunk.title for chunk in result.chunks] == ["Robotland"]


def test_top_k_limits_the_chunks(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path, top_k=2, threshold=0.0)
    document = add_document(store, agent, "Robots", ROBOT, "robots.md")
    for number in range(4):
        add_chunk(vectors, agent, document, f"robots chunk {number}", number)

    result = retrieve(settings, vectors, store, agent, "robots")

    assert len(result.chunks) == 2
    assert result.top_k == 2


def test_threshold_filters_the_chunks(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path, threshold=0.99)
    document = add_document(store, agent, "Robotland", ROBOT, "robots.md")
    add_chunk(vectors, agent, document, ROBOT)

    result = retrieve(settings, vectors, store, agent, "Robotland CEO Ada")

    assert result.refused is True
    assert result.closest is not None


def test_orphan_chunks_are_ignored(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path, threshold=0.0)
    document = add_document(store, agent, "Robotland", ROBOT, "robots.md")
    add_chunk(vectors, agent, document, ROBOT)
    collection = vectors.open_collection(agent.id, MODEL)
    vectors.add_chunk(
        collection,
        "SECRET ORPHAN about pancakes",
        {"source": "orphan", "chunk_number": 0, "title": "Orphan"},
    )

    result = retrieve(settings, vectors, store, agent, "SECRET ORPHAN about pancakes")

    assert all(chunk.document_id != "orphan" for chunk in result.chunks)
    assert result.closest is not None
    assert result.closest.title != "Orphan"


def test_empty_collection_returns_nothing(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path)

    result = retrieve(settings, vectors, store, agent, "anything")

    assert result.chunks == []
    assert result.closest is None
    assert result.refused is True


def test_format_context_includes_the_provenance(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path)
    document = add_document(store, agent, "Robotland", ROBOT, "robots.md")
    add_chunk(vectors, agent, document, ROBOT)
    result = retrieve(settings, vectors, store, agent, "Robotland CEO Ada")

    context = format_context(result.chunks)

    assert context.startswith('[1] Source: "Robotland" · chunk 0 · similarity ')
    assert ROBOT in context


def test_sources_event_describes_the_result(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path)
    document = add_document(store, agent, "Robotland", ROBOT, "robots.md")
    add_chunk(vectors, agent, document, ROBOT)
    result = retrieve(settings, vectors, store, agent, "Robotland CEO Ada")

    event = sources_event(result)

    assert event["type"] == "sources"
    assert event["refused"] is False
    assert event["top_k"] == 4
    assert event["threshold"] == 0.3
    assert event["chunks"][0]["title"] == "Robotland"
    assert event["chunks"][0]["document_id"] == document.id
    assert event["chunks"][0]["text"] == ROBOT
    assert event["closest"]["title"] == "Robotland"


def test_sources_event_for_a_refusal(tmp_path: Path) -> None:
    settings, store, vectors, agent = setup(tmp_path)
    document = add_document(store, agent, "Robotland", ROBOT, "robots.md")
    add_chunk(vectors, agent, document, ROBOT)
    result = retrieve(settings, vectors, store, agent, "a pancake recipe")

    event = sources_event(result)

    assert event["refused"] is True
    assert event["chunks"] == []
    assert event["closest"]["title"] == "Robotland"
