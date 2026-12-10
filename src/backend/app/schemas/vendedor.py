from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class VendedorBase(BaseModel):
    nome: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Nome completo do vendedor / representante",
    )

    model_config = ConfigDict(str_strip_whitespace=True)


class VendedorResponse(VendedorBase):
    id: int

    model_config = ConfigDict(from_attributes=True)
