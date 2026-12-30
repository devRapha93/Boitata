"""Gera as chaves das notificações e mostra as linhas para colar no .env.

Uso (na raiz do projeto, com o Docker rodando):
    docker compose -f infra/docker-compose.yml run --rm api python scripts/gerar_chaves.py

- VAPID_PUBLICA / VAPID_PRIVADA: identificam o Boitatá para os serviços de push dos navegadores.
  Trocar depois invalida todas as inscrições de navegador já feitas.
- SEGREDO_APP: assina os links de confirmação e de cancelamento.
"""

import base64
import secrets

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def gerar_vapid() -> tuple[str, str]:
    chave = ec.generate_private_key(ec.SECP256R1())
    privada = chave.private_numbers().private_value.to_bytes(32, "big")
    publica = chave.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64url(privada), b64url(publica)


def main() -> None:
    privada, publica = gerar_vapid()
    print("# Cole no .env (não versione estas linhas)")
    print(f"VAPID_PUBLICA={publica}")
    print(f"VAPID_PRIVADA={privada}")
    print(f"SEGREDO_APP={secrets.token_urlsafe(32)}")


if __name__ == "__main__":
    main()
