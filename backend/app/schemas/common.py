from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr


def _normalize_email(value: str) -> str:
    return value.strip().lower()


def _strip(value: str) -> str:
    return value.strip()


# Lower-cased so lookups and the uniqueness check behave the same everywhere.
NormalizedEmail = Annotated[EmailStr, AfterValidator(_normalize_email)]
StrippedStr = Annotated[str, AfterValidator(_strip)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Page[T](BaseModel):
    items: list[T]
    page: int
    page_size: int
    total: int
