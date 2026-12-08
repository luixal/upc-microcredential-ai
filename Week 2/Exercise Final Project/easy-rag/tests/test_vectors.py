from pathlib import Path

import pytest

from app.config import Settings
from app.services.vectors import VectorStore, VectorStoreError
from fakes import FakeEmbedder

AGENT_ID = "a" * 32
MODEL = "fake-embed"

CHUNKS = [
    ("Robotland builds friendly household robots.", {"source": "doc-1", "chunk_number": 0, "title": "Handbook"}),
    ("The Pallet Pup reaches 2.4 m/s on smooth floors.", {"source": "doc-1", "chunk_number": 1, "title": "Handbook"}),
    ("The CEO of Robotland is Ada Lovelace.", {"source": "doc-1", "chunk_number": 2, "title": "Handbook"}),
    ("Pancakes need flour, milk and eggs.", {"source": "doc-2", "chunk_number": 0, "title": "Recipes"}),
]


def make_store(tmp_path: Path, embedder: FakeEmbedder | None = None) -> VectorStore:
    settings = Settings(_env_file=None, data_dir=tmp_path)
    return VectorStore(settings, embedder or FakeEmbedder())


def fill(store: VectorStore, embed_model: str = MODEL):
    collection = store.open_collection(AGENT_ID, embed_model)
    for text, metadata in CHUNKS:
        store.add_chunk(collection, text, metadata)
    return collection


def test_counts_inserted_chunks(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    collection = fill(store)

    assert store.count(collection) == len(CHUNKS)


def test_search_ranks_the_matching_chunk_first(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    collection = fill(store)

    hits = store.search(collection, "how fast is the Pallet Pup?", top_k=3)

    assert hits
    assert hits[0].text == CHUNKS[1][0]
    assert hits[0].metadata["source"] == "doc-1"
    assert hits[0].metadata["title"] == "Handbook"
    assert hits[0].similarity > 0
    similarities = [hit.similarity for hit in hits]
    assert similarities == sorted(similarities, reverse=True)


def test_top_k_limits_the_results(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    collection = fill(store)

    assert len(store.search(collection, "robots", top_k=2)) == 2


def test_threshold_filters_results(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    collection = fill(store)
    closest = store.search(collection, "Pallet Pup speed", top_k=1)[0]

    above = store.search(
        collection, "Pallet Pup speed", top_k=3, threshold=closest.similarity + 0.01
    )

    assert above == []


def test_chunks_are_stored_with_their_metadata(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    collection = fill(store)

    hit = store.search(collection, "Ada Lovelace CEO", top_k=1)[0]

    assert hit.metadata["chunk_number"] == 2
    assert hit.text == CHUNKS[2][0]


def test_collection_survives_a_new_store(tmp_path: Path) -> None:
    fill(make_store(tmp_path))

    reopened = make_store(tmp_path)
    collection = reopened.open_collection(AGENT_ID, MODEL)

    assert reopened.count(collection) == len(CHUNKS)
    assert reopened.search(collection, "Pallet Pup", top_k=1)[0].text == CHUNKS[1][0]


def test_every_operation_uses_the_collection_model(tmp_path: Path) -> None:
    embedder = FakeEmbedder()
    store = make_store(tmp_path, embedder)
    collection = fill(store, "model-of-this-agent")

    store.search(collection, "anything", top_k=1)

    assert embedder.models
    assert set(embedder.models) == {"model-of-this-agent"}


def test_duplicate_chunk_raises(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    collection = fill(store)

    with pytest.raises(VectorStoreError):
        store.add_chunk(collection, "Duplicate.", CHUNKS[0][1])


def test_empty_chunk_raises(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    collection = store.open_collection(AGENT_ID, MODEL)

    with pytest.raises(VectorStoreError):
        store.add_chunk(collection, "   ", {"source": "doc-3"})


def test_destroy_removes_the_folder_and_starts_fresh(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    fill(store)
    folder = tmp_path / "collections" / AGENT_ID
    assert folder.is_dir()

    store.destroy(AGENT_ID)

    assert not folder.exists()
    collection = store.open_collection(AGENT_ID, MODEL)
    assert store.count(collection) == 0
    assert folder.is_dir()


def test_destroying_an_unknown_agent_is_harmless(tmp_path: Path) -> None:
    make_store(tmp_path).destroy("missing-agent")
