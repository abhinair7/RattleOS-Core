"""Where the numbers lie and are searched. All four answer alike, so one can take the place of another without a change elsewhere.

Exact    reads every row. Right for some hundred thousand passages, and what the others are measured against.
Faiss    the same in fast C++, in the memory of one process.
Chroma   keeps the rows in a folder, for one service.
Weaviate a server of its own, for several services at once, with search by words and by meaning together."""

from __future__ import annotations

from typing import Any, List, Protocol, Sequence, Tuple

import numpy as np

from .embed import Rows

Hits = List[Tuple[int, float]]


class Store(Protocol):
    def add(self, ids: Sequence[int], rows: Rows, texts: Sequence[str]) -> None: ...

    def search(self, row: Rows, text: str, most: int) -> Hits: ...


class Exact:
    def __init__(self) -> None:
        self.ids: List[int] = []
        self.rows: List[Rows] = []

    def add(self, ids: Sequence[int], rows: Rows, texts: Sequence[str]) -> None:
        self.ids += ids
        self.rows.append(rows)

    def search(self, row: Rows, text: str, most: int) -> Hits:
        if not self.ids:
            return []
        self.rows = [np.concatenate(self.rows)]
        with np.errstate(all="ignore"):  # NumPy warns about nothing here on some Macs.
            scores = self.rows[0] @ row.reshape(-1)
        best = np.argsort(-scores, kind="stable")[:most]
        return [(self.ids[i], float(scores[i])) for i in best]


class Faiss:
    def __init__(self, size: int) -> None:
        import faiss

        self.index = faiss.IndexIDMap2(faiss.IndexFlatIP(size))

    def add(self, ids: Sequence[int], rows: Rows, texts: Sequence[str]) -> None:
        self.index.add_with_ids(rows, np.asarray(ids, dtype=np.int64))

    def search(self, row: Rows, text: str, most: int) -> Hits:
        scores, ids = self.index.search(row.reshape(1, -1), most)
        return [(int(i), float(s)) for i, s in zip(ids[0], scores[0]) if i >= 0]


class Chroma:
    def __init__(self, folder: str, name: str = "passages") -> None:
        import chromadb

        self.collection: Any = chromadb.PersistentClient(path=folder).get_or_create_collection(name)

    def add(self, ids: Sequence[int], rows: Rows, texts: Sequence[str]) -> None:
        self.collection.upsert(ids=[str(i) for i in ids], embeddings=rows.tolist(), documents=list(texts))

    def search(self, row: Rows, text: str, most: int) -> Hits:
        found = self.collection.query(query_embeddings=[row.reshape(-1).tolist()], n_results=most, include=["distances"])
        # It gives squared distances. For rows of length one, that is 2 - 2 * similarity.
        return [(int(i), 1.0 - d / 2.0) for i, d in zip(found["ids"][0], found["distances"][0])]


class Weaviate:
    """`client` is what weaviate.connect_to_local() or connect_to_weaviate_cloud() gives. Close it when you are done."""

    def __init__(self, client: Any, name: str = "Passage") -> None:
        from weaviate.classes.config import Configure, DataType, Property

        if not client.collections.exists(name):
            client.collections.create(
                name,
                vector_config=Configure.Vectors.self_provided(),
                properties=[Property(name="number", data_type=DataType.INT), Property(name="text", data_type=DataType.TEXT)],
            )
        self.collection = client.collections.get(name)

    def add(self, ids: Sequence[int], rows: Rows, texts: Sequence[str]) -> None:
        from weaviate.util import generate_uuid5

        with self.collection.batch.dynamic() as batch:
            for i, row, text in zip(ids, rows, texts):
                batch.add_object(properties={"number": i, "text": text}, vector=row.tolist(), uuid=generate_uuid5(i))
        if self.collection.batch.failed_objects:
            raise RuntimeError(f"{len(self.collection.batch.failed_objects)} passages weren't taken.")

    def search(self, row: Rows, text: str, most: int) -> Hits:
        from weaviate.classes.query import MetadataQuery

        found = self.collection.query.hybrid(query=text, vector=row.reshape(-1).tolist(), limit=most, return_metadata=MetadataQuery(score=True))
        return [(int(o.properties["number"]), float(o.metadata.score)) for o in found.objects]
