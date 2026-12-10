from typing import Any, Optional
from sqlalchemy.types import Text, TypeDecorator

from src.backend.app.core.security import encriptar_dado, decriptar_dado


class TextoCriptografado(TypeDecorator):
    """Cifra o texto ao gravar e o decifra ao consultar o banco."""

    impl = Text
    cache_ok = True

    def __init__(self, length: int = 512, **kwargs: Any) -> None:

        super().__init__(**kwargs)

    def process_bind_param(self, valor: Optional[str], dialect: Any) -> Optional[str]:
        if valor is not None:
            return encriptar_dado(str(valor))
        return valor

    def process_result_value(self, valor: Optional[str], dialect: Any) -> Optional[str]:
        if valor is not None:
            return decriptar_dado(str(valor))
        return valor
