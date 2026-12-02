from typing import Literal

from pydantic import Field

from app.schemas.common import APIModel


class VoterImportRow(APIModel):
    row_number: int = Field(ge=2)
    email: str | None
    status: Literal["ready", "already_assigned", "invalid"]
    message: str | None = None


class VoterImportPreview(APIModel):
    rows: list[VoterImportRow]
    ready_count: int = Field(ge=0)
    already_assigned_count: int = Field(ge=0)
    invalid_count: int = Field(ge=0)


class VoterImportResult(APIModel):
    imported_count: int = Field(ge=0)
    reactivated_count: int = Field(ge=0)
    already_assigned_count: int = Field(ge=0)
