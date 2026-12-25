from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    status: str
    file_name: str
    file_format: str
    size_bytes: int
    rows_total: int
    rows_imported: int
    rows_duplicate: int
    date_from: date | None
    date_to: date | None
    created_at: datetime
    completed_at: datetime | None
    # Only filled in the reply to an upload
    warnings: list[str] = []


class IngestionErrorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    row_number: int | None
    column_name: str | None
    message: str


class ConfirmPassword(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=128)
