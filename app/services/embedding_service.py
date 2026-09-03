from openai import OpenAI

from app.core.config import settings


class EmbeddingService:
    """
    Client embedding OpenAI-compatible gateway.

    Aturan penting:
    - Selalu meminta dimensions=1536.
    - Tidak melakukan truncation otomatis.
    - Bila dimensi hasil berbeda, proses harus gagal.
    """

    def __init__(self) -> None:
        self.client = OpenAI(
            base_url=settings.router_base_url,
            api_key=settings.router_api_key,
        )

    def create_embeddings(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        response = self.client.embeddings.create(
            model=settings.embedding_model,
            input=texts,
            dimensions=settings.embedding_dim,
        )

        ordered = sorted(response.data, key=lambda item: item.index)
        embeddings: list[list[float]] = []

        for item in ordered:
            embedding = [float(value) for value in item.embedding]

            if len(embedding) != settings.embedding_dim:
                raise RuntimeError(
                    "Dimensi embedding tidak sesuai. "
                    f"Diharapkan {settings.embedding_dim}, "
                    f"diterima {len(embedding)}. "
                    "Embedding tidak akan disimpan."
                )

            embeddings.append(embedding)

        if len(embeddings) != len(texts):
            raise RuntimeError(
                "Jumlah embedding tidak sesuai dengan jumlah input chunk. "
                f"Input={len(texts)}, output={len(embeddings)}."
            )

        return embeddings


embedding_service = EmbeddingService()
