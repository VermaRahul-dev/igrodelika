from .base_lexer import BaseLexer, LanguageConfig, Token, TokenType
from .configs import CONFIGS_BY_LANG

def Lexer(lang: str) -> BaseLexer:
    """Создает настроенный экземпляр лексера по имени или расширению языка."""
    key = lang.lower().lstrip(".")
    config = CONFIGS_BY_LANG.get(key)
    if not config:
        supported = ", ".join(sorted(CONFIGS_BY_LANG.keys()))
        raise ValueError(f"Неизвестный язык '{lang}'. Доступные: {supported}")
    return BaseLexer(config)

__all__ = ["Lexer", "BaseLexer", "LanguageConfig", "Token", "TokenType", "CONFIGS_BY_LANG"]
