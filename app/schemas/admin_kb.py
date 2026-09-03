from typing import Literal

from pydantic import BaseModel, Field


class TextDocumentCreate(BaseModel):
    category_id: int
    title: str = Field(min_length=3, max_length=255)
    raw_text: str = Field(min_length=10)
    source_id: int | None = None


class ActiveUpdate(BaseModel):
    is_active: bool


class CategoryCreate(BaseModel):
    category_name: str = Field(min_length=2, max_length=100)
    category_code: str = Field(min_length=2, max_length=50)
    description: str | None = Field(default=None, max_length=500)
    sort_order: int = 0


class SourceCreate(BaseModel):
    source_name: str = Field(min_length=2, max_length=150)
    source_type: Literal["MANUAL", "PDF", "WEBSITE", "DATABASE", "WA_PREDEFINED"]
    source_location: str | None = Field(default=None, max_length=1000)
    description: str | None = Field(default=None, max_length=500)
    sync_mode: Literal["MANUAL", "SCHEDULED", "ON_DEMAND"] | None = None


class RetrievalSearchRequest(BaseModel):
    query: str = Field(
        min_length=3,
        max_length=2000,
        description="Pertanyaan atau teks pencarian semantic.",
    )
    top_k: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Jumlah maksimal chunk relevan yang dikembalikan.",
    )
