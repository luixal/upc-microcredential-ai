"""Retrieve the chunks that answer a question and format them for the prompt."""

from dataclasses import dataclass, replace

from app.config import Settings
from app.services.agents import AgentRecord, AgentStore
from app.services.vectors import VectorStore

REFUSAL_TEXT = (
    "I do not know: nothing in this agent's documents is relevant to your question."
)


@dataclass(frozen=True)
class RetrievedChunk:
    """One chunk selected for a question, with its provenance."""

    n: int
    document_id: str
    title: str
    filename: str
    doc_url: str
    md_url: str
    chunk_number: int
    similarity: float
    text: str


@dataclass(frozen=True)
class RetrievalResult:
    """The selected chunks, the best hit and the settings used."""

    chunks: list[RetrievedChunk]
    closest: RetrievedChunk | None
    top_k: int
    threshold: float

    @property
    def refused(self) -> bool:
        return not self.chunks


def retrieve(
    settings: Settings,
    vectors: VectorStore,
    store: AgentStore,
    agent: AgentRecord,
    query: str,
) -> RetrievalResult:
    """Return the agent's chunks above its threshold for ``query``.

    Chunks whose source is not in the agent's documents (orphans left by a
    failed ingestion) are ignored. ``closest`` is the best known hit even when
    it is below the threshold, so a refusal can explain itself.
    """
    top_k = (
        agent.top_k if agent.top_k is not None else settings.retrieval_top_k
    )
    threshold = (
        agent.threshold
        if agent.threshold is not None
        else settings.retrieval_threshold
    )
    embed_model = agent.embed_model or settings.embed_model
    collection = vectors.open_collection(agent.id, embed_model)
    hits = vectors.search(collection, query, top_k=top_k)
    documents = {document.id: document for document in store.list_documents(agent.id)}

    known: list[RetrievedChunk] = []
    for hit in hits:
        document = documents.get(str(hit.metadata.get("source", "")))
        if document is None:
            continue
        known.append(
            RetrievedChunk(
                n=len(known) + 1,
                document_id=document.id,
                title=document.title,
                filename=document.filename,
                doc_url=document.doc_url,
                md_url=document.md_url,
                chunk_number=int(hit.metadata.get("chunk_number", 0)),
                similarity=hit.similarity,
                text=hit.text,
            )
        )

    selected = [chunk for chunk in known if chunk.similarity >= threshold]
    selected = [
        replace(chunk, n=position)
        for position, chunk in enumerate(selected, start=1)
    ]
    return RetrievalResult(
        chunks=selected,
        closest=known[0] if known else None,
        top_k=top_k,
        threshold=threshold,
    )


def format_context(chunks: list[RetrievedChunk]) -> str:
    """Render the chunks for the ``{context}`` gap, with their provenance."""
    return "\n\n".join(
        f'[{chunk.n}] Source: "{chunk.title}" · chunk {chunk.chunk_number} · '
        f"similarity {chunk.similarity:.2f}\n{chunk.text}"
        for chunk in chunks
    )


def _chunk_payload(chunk: RetrievedChunk) -> dict[str, object]:
    return {
        "n": chunk.n,
        "document_id": chunk.document_id,
        "title": chunk.title,
        "filename": chunk.filename,
        "doc_url": chunk.doc_url,
        "md_url": chunk.md_url,
        "chunk_number": chunk.chunk_number,
        "similarity": chunk.similarity,
        "text": chunk.text,
    }


def sources_event(result: RetrievalResult) -> dict[str, object]:
    """The ``sources`` SSE event (also used as the ``sources`` of /api/chat)."""
    closest = result.closest
    return {
        "type": "sources",
        "refused": result.refused,
        "top_k": result.top_k,
        "threshold": result.threshold,
        "chunks": [_chunk_payload(chunk) for chunk in result.chunks],
        "closest": (
            {
                "title": closest.title,
                "chunk_number": closest.chunk_number,
                "similarity": closest.similarity,
            }
            if closest is not None
            else None
        ),
    }