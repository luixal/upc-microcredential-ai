"""Deterministic fakes for tests, so no test needs a real model server."""

import hashlib
import math
import re
from collections.abc import Sequence


class FakeEmbedder:
    """Hashed bag-of-words embedder: shared words give a higher cosine.

    It records the models it was asked to use, so tests can check that every
    collection embeds with the model it was opened with.
    """

    dimensions = 256

    def __init__(self) -> None:
        self.models: list[str] = []

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        self.models.append(model)
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.sha256(word.encode()).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            vector[index] += 1.0
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]
