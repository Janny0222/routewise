from typing import Annotated, ClassVar, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, model_validator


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


class PatchModel(BaseModel):
    """Base for PATCH bodies. Omitted fields are left alone; `null` is accepted only
    for fields listed in NULLABLE (it means "clear this"). Anything else gets a 422
    instead of reaching a NOT NULL column."""

    NULLABLE: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def _no_null_for_required(self) -> Self:
        for name in self.model_fields_set:
            if getattr(self, name) is None and name not in self.NULLABLE:
                raise ValueError(f"{name.replace('_', ' ').capitalize()} can't be empty.")
        return self
