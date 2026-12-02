"""
Testa a chave do Gemini e os dois modelos configurados no .env.

Uso:
    python teste_chave_direta.py

Gasta 1 requisição de cada modelo (2 no total).
"""

import time

from google import genai

from app.core.config import (
    GEMINI_API_KEY,
    GEMINI_MODEL_ANALISE,
    GEMINI_MODEL_RECOMENDACAO
)


def main():

    if not GEMINI_API_KEY:
        print("❌ GEMINI_API_KEY não está no .env")
        return

    client = genai.Client(api_key=GEMINI_API_KEY)

    for funcao, modelo in (
        ("análise", GEMINI_MODEL_ANALISE),
        ("recomendação", GEMINI_MODEL_RECOMENDACAO),
    ):

        inicio = time.perf_counter()

        try:

            resposta = client.models.generate_content(
                model=modelo,
                contents="Responda apenas OK"
            )

            print(
                f"✅ {funcao:<13} {modelo}: {resposta.text.strip()!r} "
                f"({time.perf_counter() - inicio:.1f}s)"
            )

        except Exception as erro:

            print(f"❌ {funcao:<13} {modelo}: {type(erro).__name__}: {erro}")


if __name__ == "__main__":
    main()
