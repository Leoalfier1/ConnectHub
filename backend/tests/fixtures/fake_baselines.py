from __future__ import annotations

import copy


class FakeRepository:
    def __init__(self, *, service: dict, documents: list[dict], fields_by_document: dict[str, list[dict]], chunks: list[dict]) -> None:
        self.service = copy.deepcopy(service)
        self.documents = copy.deepcopy(documents)
        self.fields_by_document = copy.deepcopy(fields_by_document)
        self.chunks = copy.deepcopy(chunks)
        self.chunk_calls: list[dict] = []

    def get_services(self) -> list[dict]:
        return [copy.deepcopy(self.service)]

    def get_service_keywords_cached(self) -> list[str]:
        keywords = self.service.get("keywords")
        return list(keywords) if isinstance(keywords, list) else []

    def get_service_by_id(self, service_id: str) -> dict | None:
        if str(service_id) == str(self.service.get("id")):
            return copy.deepcopy(self.service)
        return None

    def get_documents_for_service(self, service_id: str) -> list[dict]:
        if str(service_id) != str(self.service.get("id")):
            return []
        return copy.deepcopy(self.documents)

    def get_approved_documents_for_service(self, service_id: str) -> list[dict]:
        docs = self.get_documents_for_service(service_id)
        return [
            doc
            for doc in docs
            if doc.get("status") == "approved" and doc.get("published_at")
        ]

    def is_public_document(self, document: dict) -> bool:
        return bool(document.get("status") == "approved" and document.get("published_at"))

    def get_document_fields_for_documents(self, document_ids, service_id=None):
        result: dict[str, list[dict]] = {}
        for doc_id in document_ids or []:
            result[str(doc_id)] = copy.deepcopy(self.fields_by_document.get(str(doc_id), []))
        return result

    def search_field_chunks(self, service_id: str, query_vector: list[float], top_k: int, today=None):
        self.chunk_calls.append(
            {
                "service_id": str(service_id),
                "query_vector": list(query_vector),
                "top_k": int(top_k),
            }
        )
        return copy.deepcopy(self.chunks[: max(1, int(top_k))])

    def get_document_by_id(self, document_id: str) -> dict | None:
        for doc in self.documents:
            if str(doc.get("id")) == str(document_id):
                return copy.deepcopy(doc)
        return None

    def count_embedded_chunks_for_service(self, service_id: str) -> int:
        if str(service_id) != str(self.service.get("id")):
            return 0
        return len(self.chunks)

    def get_chunks_for_documents(self, document_ids):
        ids = {str(doc_id) for doc_id in (document_ids or [])}
        grouped = {doc_id: [] for doc_id in ids}
        for chunk in self.chunks:
            doc_id = str(chunk.get("document_id") or "")
            if doc_id in grouped:
                grouped[doc_id].append(copy.deepcopy(chunk))
        return grouped


class FakeEmbedder:
    def __init__(self, vector: list[float] | None = None, fail: bool = False) -> None:
        self.vector = list(vector or [1.0, 0.0, 0.0])
        self.fail = fail
        self.calls: list[str] = []

    def embed(self, query: str) -> list[float]:
        self.calls.append(str(query))
        if self.fail:
            raise RuntimeError("embed failed")
        return list(self.vector)

    async def aembed(self, query: str) -> list[float]:
        self.calls.append(str(query))
        if self.fail:
            raise RuntimeError("embed failed")
        return list(self.vector)
