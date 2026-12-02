"""
Compara os dois modelos do Gemini nas mesmas entradas (material para o TCC
e para confirmar qual modelo fica com cada função).

Uso:
    # Análise: todas as fotos de uma pasta, nos dois modelos
    python comparar_modelos.py --fotos comparacao/fotos

    # Recomendação: um pedido por linha, usando o guarda-roupa de uma conta
    python comparar_modelos.py --pedidos comparacao/pedidos.txt --codigo PLU-XXXXXXXXXX

    # Os dois juntos
    python comparar_modelos.py --fotos comparacao/fotos --pedidos comparacao/pedidos.txt --codigo PLU-XXXXXXXXXX

Gera em relatorios/:
- comparacao_analise.csv       : 1 linha por foto x modelo, com os atributos extraídos;
- comparacao_recomendacao.csv  : 1 linha por pedido x modelo, com o look e a justificativa.
A coluna "nota_manual" fica vazia para vocês avaliarem (ex.: 0 a 5).

Detalhes:
- Sem plano B: cada linha usa exatamente o modelo indicado.
- Nada é salvo no banco (nem peças, nem recomendações, nem métricas).
- Recomendação sem histórico, para os dois modelos partirem do mesmo ponto.
- Gasta 1 requisição por foto e 1 por pedido EM CADA MODELO. Use a chave
  dos desenvolvedores, não a dos participantes.
- Pausa entre chamadas (--pausa) para não estourar o limite por minuto.
"""

import argparse
import csv
import time
from functools import partial
from pathlib import Path

from app.core.config import (
    GEMINI_MODEL_ANALISE,
    GEMINI_MODEL_RECOMENDACAO,
    PASTA_RELATORIOS
)
from app.core.exceptions import ErroAplicacao
from app.core.urls import url_publica
from app.database import SessionLocal
from app.models import Roupa
from app.services.metricas_service import Medicao, executar_com


EXTENSOES = {".jpg", ".jpeg", ".png", ".webp"}

MODELOS = (GEMINI_MODEL_ANALISE, GEMINI_MODEL_RECOMENDACAO)


def _lista(valor):

    return ", ".join(valor) if isinstance(valor, (list, tuple)) else ("" if valor is None else str(valor))


def _seg(ms):

    return "" if ms is None else f"{ms / 1000:.2f}".replace(".", ",")


def _escrever(nome, cabecalho, linhas):

    PASTA_RELATORIOS.mkdir(parents=True, exist_ok=True)

    caminho = PASTA_RELATORIOS / nome

    with caminho.open("w", newline="", encoding="utf-8-sig") as arquivo:

        escritor = csv.writer(arquivo, delimiter=";")

        escritor.writerow(cabecalho)

        escritor.writerows(linhas)

    return caminho


def _chamar(funcao):
    """Roda a função medindo tempo e tokens. Devolve (resultado, medicao, erro)."""

    medicao = Medicao(tipo="comparacao")

    try:
        resultado = executar_com(medicao, funcao)
        return resultado, medicao, None
    except ErroAplicacao as erro:
        return None, medicao, erro


# ==========================
# Análise
# ==========================

def comparar_analise(pasta, pausa):

    from app.services.gemini_service import analisar_imagem
    from app.services.imagem_service import processar_foto_peca

    fotos = sorted(p for p in Path(pasta).iterdir() if p.suffix.lower() in EXTENSOES)

    if not fotos:
        print(f"Nenhuma foto em {pasta}")
        return None

    linhas = []

    for numero, foto in enumerate(fotos, start=1):

        print(f"[{numero}/{len(fotos)}] {foto.name}: removendo fundo...")

        try:
            png = processar_foto_peca(foto.read_bytes())
        except ErroAplicacao as erro:
            print(f"   ⚠ foto ignorada: {erro.mensagem}")
            continue

        for modelo in MODELOS:

            roupa, medicao, erro = _chamar(
                partial(analisar_imagem, png, None, modelo=modelo, usar_reserva=False)
            )

            dados = roupa.model_dump() if roupa else {}

            print(f"   {modelo}: {'ok' if roupa else 'falhou (' + (medicao.motivo_erro or '?') + ')'}"
                  f" {dados.get('categoria', '')} {dados.get('nome', '')}")

            linhas.append([
                foto.name, modelo, "1" if roupa else "0",
                medicao.motivo_erro or (type(erro).__name__ if erro else ""),
                _seg(medicao.tempo_gemini_ms), medicao.tokens_entrada or "",
                medicao.tokens_saida or "", medicao.tokens_raciocinio or "",
                dados.get("nome", ""), dados.get("tipo", ""), dados.get("categoria", ""),
                _lista(dados.get("cores")), _lista(dados.get("paleta_cores")),
                dados.get("estilo", ""), dados.get("formalidade", ""), dados.get("tecido") or "",
                _lista(dados.get("ocasioes")), _lista(dados.get("estacoes")),
                "" if not dados else ("sim" if dados.get("pode_sobrepor") else "não"),
                dados.get("descricao", ""), "",
            ])

            time.sleep(pausa)

    return _escrever(
        "comparacao_analise.csv",
        [
            "foto", "modelo", "sucesso", "motivo_erro", "tempo_gemini_s", "tokens_entrada",
            "tokens_saida", "tokens_raciocinio", "nome", "tipo", "categoria", "cores",
            "paleta_cores", "estilo", "formalidade", "tecido", "ocasioes", "estacoes",
            "pode_sobrepor", "descricao", "nota_manual",
        ],
        linhas
    )


# ==========================
# Recomendação
# ==========================

def _guarda_roupa(codigo):
    """Mesmos campos que o /recomendar-look envia para gerar_recomendacao."""

    from app.services.usuario_service import buscar_usuario_por_codigo

    usuario = buscar_usuario_por_codigo(codigo)

    if usuario is None:
        return None

    db = SessionLocal()

    try:

        return [
            {
                "id": r.id, "nome": r.nome, "tipo": r.tipo, "categoria": r.categoria,
                "cores": r.cores, "paleta_cores": r.paleta_cores, "estilo": r.estilo,
                "formalidade": r.formalidade, "tecido": r.tecido, "ocasioes": r.ocasioes,
                "estacoes": r.estacoes, "descricao": r.descricao,
                "pode_sobrepor": bool(r.pode_sobrepor),
                "imagem": url_publica(r.imagem_url),
                "miniatura": url_publica(r.miniatura_url or r.imagem_url),
            }
            for r in db.query(Roupa).filter(Roupa.usuario_id == usuario.id).all()
        ]

    finally:

        db.close()


def comparar_recomendacao(arquivo, codigo, pausa):

    from app.services.recomendacao_service import gerar_recomendacao, pecas_do_look

    pedidos = [
        linha.strip()
        for linha in Path(arquivo).read_text(encoding="utf-8").splitlines()
        if linha.strip() and not linha.strip().startswith("#")
    ]

    if not pedidos:
        print(f"Nenhum pedido em {arquivo}")
        return None

    roupas = _guarda_roupa(codigo)

    if roupas is None:
        print(f"Código {codigo} não encontrado")
        return None

    if not roupas:
        print(f"A conta {codigo} não tem peças cadastradas")
        return None

    print(f"Guarda-roupa: {len(roupas)} peças")

    linhas = []

    for numero, pedido in enumerate(pedidos, start=1):

        print(f"[{numero}/{len(pedidos)}] {pedido[:60]}")

        for modelo in MODELOS:

            resultado, medicao, erro = _chamar(
                partial(gerar_recomendacao, pedido, roupas, [], modelo=modelo, usar_reserva=False)
            )

            pecas = ""

            if resultado and resultado.look:
                pecas = " + ".join(
                    f"{vaga}: {peca.id} {peca.nome}"
                    for vaga, peca in pecas_do_look(resultado.look)
                )

            print(f"   {modelo}: {medicao.tipo_resposta or 'falhou (' + (medicao.motivo_erro or '?') + ')'}")

            linhas.append([
                pedido, modelo, "1" if resultado else "0",
                medicao.motivo_erro or (type(erro).__name__ if erro else ""),
                medicao.tipo_resposta or "", _seg(medicao.tempo_gemini_ms),
                medicao.tokens_entrada or "", medicao.tokens_saida or "",
                medicao.tokens_raciocinio or "",
                "" if medicao.correcoes_look is None else medicao.correcoes_look,
                pecas, resultado.justificativa if resultado else "", "",
            ])

            time.sleep(pausa)

    return _escrever(
        "comparacao_recomendacao.csv",
        [
            "pedido", "modelo", "sucesso", "motivo_erro", "tipo_resposta", "tempo_gemini_s",
            "tokens_entrada", "tokens_saida", "tokens_raciocinio", "correcoes_look",
            "pecas", "justificativa", "nota_manual",
        ],
        linhas
    )


def main():

    parser = argparse.ArgumentParser(description="Compara os modelos do Gemini do PLUM.")
    parser.add_argument("--fotos", help="pasta com fotos de peças (jpg/png/webp)")
    parser.add_argument("--pedidos", help="arquivo .txt com um pedido de look por linha")
    parser.add_argument("--codigo", help="código PLU da conta cujo guarda-roupa será usado")
    parser.add_argument("--pausa", type=float, default=5.0,
                        help="segundos entre chamadas (padrão 5, fica abaixo de 15/min)")
    args = parser.parse_args()

    if not args.fotos and not args.pedidos:
        parser.error("informe --fotos e/ou --pedidos")

    if args.pedidos and not args.codigo:
        parser.error("--pedidos precisa de --codigo (conta com peças cadastradas)")

    print(f"Modelos: {', '.join(MODELOS)}\n")

    gerados = []

    if args.fotos:
        gerados.append(comparar_analise(args.fotos, args.pausa))

    if args.pedidos:
        gerados.append(comparar_recomendacao(args.pedidos, args.codigo, args.pausa))

    for caminho in filter(None, gerados):
        print(f"\n📄 {caminho}")


if __name__ == "__main__":
    main()
