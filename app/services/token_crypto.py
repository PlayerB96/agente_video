"""Cifrado simétrico de tokens OAuth con Fernet."""

from cryptography.fernet import Fernet, InvalidToken

from app.agent.tools.base import ToolError


class TokenCrypto:
    """Cifra y descifra tokens de acceso/refresh para guardarlos en SQLite."""

    def __init__(self, key: str) -> None:
        raw = key.strip()
        if not raw:
            raise ToolError("Falta TOKEN_ENCRYPTION_KEY en .env para cifrar tokens de redes")
        try:
            self._fernet = Fernet(raw.encode("utf-8"))
        except Exception as exc:
            raise ToolError(
                "TOKEN_ENCRYPTION_KEY inválida. Genera una con: "
                'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
            ) from exc

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
        except InvalidToken as exc:
            raise ToolError("No se pudo descifrar el token guardado; reconecta la cuenta") from exc
