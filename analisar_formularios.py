"""
Análise das respostas dos formulários do Google Forms (para o TCC).

1. No Google Forms, aba Respostas → ⋮ → "Baixar respostas (.csv)" (ou, na
   planilha, Arquivo → Fazer download → CSV). Faça isso nos 3 formulários.
2. Rode:

    python analisar_formularios.py --inicial inicial.csv --diario diario.csv --final final.csv
    python analisar_formularios.py ... --grupo 1          # só o grupo 1
    python analisar_formularios.py ... --sem-banco        # sem consultar o banco (sem grupos)

Calcula:
- SUS (0 a 100) por participante e do grupo, com a classificação;
- NPS (−100 a +100) e quem continuaria usando o app;
- hábitos antes (inicial) × depois (final), pareados por participante,
  com o teste de Wilcoxon pareado (se o scipy estiver instalado);
- curva do formulário diário por dia do estudo.

Gera em relatorios/formularios[_grupoN]/: resumo.csv, participantes.csv e
diario_por_dia.csv (";" e vírgula decimal, para o Excel em português).

As colunas são encontradas pelo texto das perguntas (docs/FORMULARIOS.md).
Se vocês usarem outro texto na SUS, informe a posição da 1ª afirmação com
--sus-coluna N (contando a partir de 1, as 10 afirmações em sequência).
"""

import argparse
import csv
import statistics
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

from app.core.config import PASTA_RELATORIOS


CODIGOS_TESTE = {"PLU-TESTE00001", "PLU-ABCDE12345"}

EMAILS_TESTE = {"teste@exemplo.com", "ana@exemplo.com"}


# ==========================
# Leitura
# ==========================

def _normalizar(texto):

    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()

    return " ".join(texto.lower().split())


def ler_csv(caminho):
    """(cabeçalho, linhas) de um CSV exportado do Forms ou do Planilhas."""

    texto = Path(caminho).read_text(encoding="utf-8-sig")

    try:
        dialeto = csv.Sniffer().sniff(texto[:5000], delimiters=",;\t")
    except csv.Error:
        dialeto = csv.excel

    linhas = list(csv.reader(texto.splitlines(), dialeto))

    if not linhas:
        return [], []

    return linhas[0], [l for l in linhas[1:] if any(c.strip() for c in l)]


def coluna(cabecalho, *palavras, obrigatoria=False, nome=""):
    """Índice da 1ª coluna cujo título contém todas as palavras (sem acentos)."""

    alvos = [_normalizar(p) for p in palavras]

    for indice, titulo in enumerate(cabecalho):

        normal = _normalizar(titulo)

        if all(alvo in normal for alvo in alvos):
            return indice

    if obrigatoria:
        sys.exit(f"❌ Coluna não encontrada{' (' + nome + ')' if nome else ''}: {' + '.join(palavras)}")

    return None


def _valor(linha, indice):

    if indice is None or indice >= len(linha):
        return ""

    return linha[indice].strip()


def _numero(texto):

    try:
        return float(str(texto).replace(",", "."))
    except (TypeError, ValueError):
        return None


# ==========================
# Escalas
# ==========================

# H-TEMPO: faixa → posição (1 a 5) e minutos aproximados (ponto médio)
FAIXAS_TEMPO = (
    ("menos de 2", 1, 1.0),
    ("2 a 5", 2, 3.5),
    ("5 a 10", 3, 7.5),
    ("10 a 20", 4, 15.0),
    ("mais de 20", 5, 25.0),
)

ROTULO_TEMPO = {1: "Menos de 2 min", 2: "2 a 5 min", 3: "5 a 10 min", 4: "10 a 20 min", 5: "Mais de 20 min"}


def faixa_tempo(texto):

    normal = _normalizar(texto)

    for prefixo, posicao, _ in FAIXAS_TEMPO:
        if normal.startswith(prefixo):
            return posicao

    return None


def minutos_tempo(posicao):

    return next((m for _, p, m in FAIXAS_TEMPO if p == posicao), None)


def trocas(texto):

    normal = _normalizar(texto)

    if normal.startswith("3"):
        return 3

    numero = _numero(normal)

    return int(numero) if numero is not None else None


# Afirmações da SUS na ordem (trechos sem acento, ver docs/FORMULARIOS.md)
TRECHOS_SUS = (
    "com frequencia",
    "desnecessariamente complexo",
    "facil de usar",
    "ajuda de uma pessoa",
    "bem integradas",
    "inconsistencia",
    "aprenderia",
    "muito complicado",
    "confiante",
    "aprender muitas coisas",
)


def colunas_sus(cabecalho, primeira=None):

    if primeira:
        return list(range(primeira - 1, primeira + 9))

    indices = [coluna(cabecalho, trecho) for trecho in TRECHOS_SUS]

    faltando = [str(n) for n, i in enumerate(indices, start=1) if i is None]

    if faltando:
        print(f"⚠ SUS: afirmações não encontradas ({', '.join(faltando)}). "
              "Use --sus-coluna N para indicar a posição da 1ª afirmação.")
        return None

    return indices


def nota_sus(respostas):
    """10 respostas de 1 a 5 → nota de 0 a 100 (Brooke, 1996). None se faltar alguma."""

    if len(respostas) != 10 or any(r is None or not 1 <= r <= 5 for r in respostas):
        return None

    soma = sum((r - 1) if n % 2 == 0 else (5 - r) for n, r in enumerate(respostas))

    return soma * 2.5


def classificar_sus(nota):

    if nota is None:
        return ""

    if nota >= 80.3:
        return "excelente"

    if nota >= 68:
        return "boa (acima da média)"

    if nota >= 51:
        return "aceitável (abaixo da média)"

    return "ruim"


def nps(notas):
    """(NPS, % promotores, % neutros, % detratores)."""

    notas = [n for n in notas if n is not None]

    if not notas:
        return None, None, None, None

    promotores = 100 * sum(1 for n in notas if n >= 9) / len(notas)
    detratores = 100 * sum(1 for n in notas if n <= 6) / len(notas)

    return promotores - detratores, promotores, 100 - promotores - detratores, detratores


# ==========================
# Formulários
# ==========================

def _identificar(cabecalho, nome):

    return (
        coluna(cabecalho, "codigo plu", obrigatoria=True, nome=nome),
        coluna(cabecalho, "mail"),
    )


def _teste(codigo, email):

    return codigo in CODIGOS_TESTE or email in EMAILS_TESTE or not codigo


def _habitos(cabecalho):

    return {
        "tempo": coluna(cabecalho, "quanto tempo", "decidir"),
        "trocas": coluna(cabecalho, "vezes", "roupa"),
        "satisfacao": coluna(cabecalho, "satisfeit"),
        "confianca": coluna(cabecalho, "confianca"),
    }


def _ler_habitos(linha, colunas):

    return {
        "tempo": faixa_tempo(_valor(linha, colunas["tempo"])),
        "trocas": trocas(_valor(linha, colunas["trocas"])),
        "satisfacao": _numero(_valor(linha, colunas["satisfacao"])),
        "confianca": _numero(_valor(linha, colunas["confianca"])),
    }


def ler_unico(caminho, nome, extras=None):
    """Formulário respondido uma vez (inicial/final): última resposta por código."""

    cabecalho, linhas = ler_csv(caminho)

    col_codigo, col_email = _identificar(cabecalho, nome)

    habitos = _habitos(cabecalho)

    por_codigo = {}

    for linha in linhas:

        codigo = _valor(linha, col_codigo).upper()
        email = _valor(linha, col_email).lower()

        if _teste(codigo, email):
            continue

        registro = {"habitos": _ler_habitos(linha, habitos)}

        if extras:
            registro.update(extras(linha))

        por_codigo[codigo] = registro

    return por_codigo, cabecalho


def ler_diario(caminho):
    """Formulário diário: última resposta por (código, dia)."""

    cabecalho, linhas = ler_csv(caminho)

    col_codigo, col_email = _identificar(cabecalho, "diário")

    col_dia = coluna(cabecalho, "dia do estudo", obrigatoria=True, nome="diário")

    habitos = _habitos(cabecalho)

    extras = {
        "usou": coluna(cabecalho, "usou o plum hoje"),
        "recomendacoes": coluna(cabecalho, "quantas recomendacoes"),
        "look": coluna(cabecalho, "usou o look"),
        "sentido": coluna(cabecalho, "fizeram sentido"),
        "analise": coluna(cabecalho, "analise", "correta"),
    }

    por_dia = {}

    for linha in linhas:

        codigo = _valor(linha, col_codigo).upper()
        email = _valor(linha, col_email).lower()

        dia = _numero(_valor(linha, col_dia))

        if _teste(codigo, email) or dia is None:
            continue

        recomendacoes = _normalizar(_valor(linha, extras["recomendacoes"]))

        por_dia[(codigo, int(dia))] = {
            "habitos": _ler_habitos(linha, habitos),
            "usou": _normalizar(_valor(linha, extras["usou"])).startswith("sim"),
            "recomendacoes": (
                5 if recomendacoes.startswith("5") else _numero(recomendacoes)
            ),
            "look_inteiro": _normalizar(_valor(linha, extras["look"])).startswith("sim, inteiro"),
            "sentido": _numero(_valor(linha, extras["sentido"])),
            "analise": _numero(_valor(linha, extras["analise"])),
        }

    return por_dia


# ==========================
# Estatística
# ==========================

def _mediana(valores):

    valores = [v for v in valores if v is not None]

    return statistics.median(valores) if valores else None


def _media(valores):

    valores = [v for v in valores if v is not None]

    return statistics.mean(valores) if valores else None


def wilcoxon_pareado(antes, depois):
    """(n de pares, valor-p) do teste de Wilcoxon pareado, ou p None sem scipy."""

    pares = [(a, d) for a, d in zip(antes, depois) if a is not None and d is not None]

    if len(pares) < 2 or all(a == d for a, d in pares):
        return len(pares), None

    try:
        from scipy.stats import wilcoxon
    except ImportError:
        return len(pares), None

    try:
        return len(pares), float(wilcoxon([a for a, _ in pares], [d for _, d in pares]).pvalue)
    except ValueError:
        return len(pares), None


# ==========================
# Saída
# ==========================

def _num(valor, casas=1):

    if valor is None:
        return ""

    if isinstance(valor, bool):
        return "sim" if valor else "não"

    if isinstance(valor, int):
        return str(valor)

    return f"{valor:.{casas}f}".replace(".", ",")


def _escrever(pasta, nome, cabecalho, linhas):

    pasta.mkdir(parents=True, exist_ok=True)

    caminho = pasta / nome

    with caminho.open("w", newline="", encoding="utf-8-sig") as arquivo:
        escritor = csv.writer(arquivo, delimiter=";")
        escritor.writerow(cabecalho)
        escritor.writerows(linhas)

    return caminho


def _grupos_do_banco(codigos):

    from app.database import SessionLocal
    from app.models import Usuario

    db = SessionLocal()

    try:
        return {
            u.codigo_recuperacao: u.grupo_id
            for u in db.query(Usuario).filter(Usuario.codigo_recuperacao.in_(list(codigos)))
        }
    finally:
        db.close()


def main():

    parser = argparse.ArgumentParser(description="Análise dos formulários do PLUM")
    parser.add_argument("--inicial", help="CSV do formulário inicial")
    parser.add_argument("--diario", help="CSV do formulário diário")
    parser.add_argument("--final", help="CSV do formulário final")
    parser.add_argument("--grupo", type=int, nargs="+", help="só estes grupos (consulta o banco)")
    parser.add_argument("--sem-banco", action="store_true", help="não consulta o banco (sem grupos)")
    parser.add_argument("--sus-coluna", type=int, help="posição (a partir de 1) da 1ª afirmação da SUS")
    args = parser.parse_args()

    if not (args.inicial or args.diario or args.final):
        parser.error("informe pelo menos um CSV (--inicial, --diario ou --final)")

    if args.grupo and args.sem_banco:
        parser.error("--grupo precisa do banco (não use --sem-banco)")

    inicial = ler_unico(args.inicial, "inicial")[0] if args.inicial else {}

    diario = ler_diario(args.diario) if args.diario else {}

    final = {}

    if args.final:

        cabecalho_final, _ = ler_csv(args.final)

        indices_sus = colunas_sus(cabecalho_final, args.sus_coluna)
        col_nps = coluna(cabecalho_final, "recomendaria")
        col_continuaria = coluna(cabecalho_final, "continuaria")

        def extras(linha):
            respostas = [_numero(_valor(linha, i)) for i in indices_sus] if indices_sus else []
            return {
                "sus": nota_sus(respostas),
                "nps": _numero(_valor(linha, col_nps)),
                "continuaria": _valor(linha, col_continuaria),
            }

        final = ler_unico(args.final, "final", extras)[0]

    codigos = set(inicial) | set(final) | {c for c, _ in diario}

    grupos = {} if args.sem_banco else _grupos_do_banco(codigos)

    if args.grupo:
        codigos = {c for c in codigos if grupos.get(c) in args.grupo}

    pasta = PASTA_RELATORIOS / ("formularios" + (f"_grupo{'-'.join(map(str, args.grupo))}" if args.grupo else ""))

    resumo = []

    def add(secao, metrica, valor, casas=1):
        resumo.append((secao, metrica, valor, casas))

    add("participantes", "responderam o inicial", sum(1 for c in codigos if c in inicial), 0)
    add("participantes", "responderam o final", sum(1 for c in codigos if c in final), 0)
    add("participantes", "responderam algum diário", len({c for c, _ in diario if c in codigos}), 0)

    # ---------- SUS e NPS ----------
    notas_sus = [final[c]["sus"] for c in codigos if c in final and final[c]["sus"] is not None]

    if notas_sus:
        media = statistics.mean(notas_sus)
        add("SUS", "respostas válidas", len(notas_sus), 0)
        add("SUS", "média", media)
        add("SUS", "mediana", statistics.median(notas_sus))
        add("SUS", "desvio padrão", statistics.stdev(notas_sus) if len(notas_sus) > 1 else None)
        add("SUS", "mínimo", min(notas_sus))
        add("SUS", "máximo", max(notas_sus))
        add("SUS", "classificação da média", classificar_sus(media))

    valor_nps, promotores, neutros, detratores = nps([final[c]["nps"] for c in codigos if c in final])

    if valor_nps is not None:
        add("NPS", "NPS (−100 a +100)", valor_nps)
        add("NPS", "promotores 9-10 (%)", promotores)
        add("NPS", "neutros 7-8 (%)", neutros)
        add("NPS", "detratores 0-6 (%)", detratores)

    continuaria = defaultdict(int)

    for c in codigos:
        if c in final and final[c]["continuaria"]:
            continuaria[final[c]["continuaria"]] += 1

    total_continuaria = sum(continuaria.values())

    for resposta, qtd in sorted(continuaria.items(), key=lambda par: -par[1]):
        add("continuaria usando", f"{resposta} (%)", 100 * qtd / total_continuaria)

    # ---------- Antes × depois (pareado) ----------
    pareados = sorted(c for c in codigos if c in inicial and c in final)

    for habito, rotulo, casas in (
        ("tempo", "tempo para decidir (faixa 1 a 5)", 1),
        ("trocas", "trocas de roupa (0 a 3)", 1),
        ("satisfacao", "satisfação com o look (0 a 10)", 1),
        ("confianca", "confiança de que combina (0 a 10)", 1),
    ):
        antes = [inicial[c]["habitos"][habito] for c in pareados]
        depois = [final[c]["habitos"][habito] for c in pareados]

        n, p = wilcoxon_pareado(antes, depois)

        if not n:
            continue

        secao = f"inicial × final - {rotulo}"

        add(secao, "pares", n, 0)
        add(secao, "mediana antes", _mediana(antes), casas)
        add(secao, "mediana depois", _mediana(depois), casas)
        add(secao, "diferença mediana (depois − antes)",
            _mediana([d - a for a, d in zip(antes, depois) if a is not None and d is not None]), casas)
        add(secao, "Wilcoxon pareado: valor-p", p, 3)

        if habito == "tempo":
            add(secao, "minutos aproximados antes (mediana)", minutos_tempo(round(_mediana(antes))), 1)
            add(secao, "minutos aproximados depois (mediana)", minutos_tempo(round(_mediana(depois))), 1)

    if pareados and len(pareados) < 6:
        add("observação", "poucos pares", "com menos de 6 pares o teste de Wilcoxon tem pouco poder", 0)

    # ---------- Diário por dia ----------
    linhas_dia = []

    por_dia = defaultdict(list)

    for (codigo, dia), registro in diario.items():
        if codigo in codigos:
            por_dia[(grupos.get(codigo), dia)].append(registro)

    for (grupo, dia), registros in sorted(por_dia.items(), key=lambda par: ((par[0][0] is None, par[0][0]), par[0][1])):

        usaram = [r for r in registros if r["usou"]]

        linhas_dia.append([
            _num(grupo), dia, len(registros),
            _num(100 * len(usaram) / len(registros)),
            _num(_mediana([r["habitos"]["tempo"] for r in registros])),
            _num(_mediana([r["habitos"]["trocas"] for r in registros])),
            _num(_mediana([r["habitos"]["satisfacao"] for r in registros])),
            _num(_mediana([r["habitos"]["confianca"] for r in registros])),
            _num(_mediana([r["recomendacoes"] for r in usaram])),
            _num(100 * sum(1 for r in usaram if r["look_inteiro"]) / len(usaram) if usaram else None),
            _num(_mediana([r["sentido"] for r in usaram])),
            _num(_mediana([r["analise"] for r in registros])),
        ])

    if diario:
        respostas_validas = [r for (c, _), r in diario.items() if c in codigos]
        if respostas_validas:
            add("diário", "respostas", len(respostas_validas), 0)
            add("diário", "usou o PLUM no dia (%)",
                100 * sum(1 for r in respostas_validas if r["usou"]) / len(respostas_validas))
            add("diário", "satisfação com o look - mediana",
                _mediana([r["habitos"]["satisfacao"] for r in respostas_validas]))
            add("diário", "recomendações até decidir - mediana",
                _mediana([r["recomendacoes"] for r in respostas_validas if r["usou"]]))

    # ---------- Por participante ----------
    linhas_participantes = []

    for codigo in sorted(codigos):

        ini = inicial.get(codigo, {}).get("habitos", {})
        fim = final.get(codigo, {}).get("habitos", {})
        dias = [r for (c, _), r in diario.items() if c == codigo]

        linhas_participantes.append([
            codigo, _num(grupos.get(codigo)),
            ROTULO_TEMPO.get(ini.get("tempo"), ""), ROTULO_TEMPO.get(fim.get("tempo"), ""),
            _num(ini.get("trocas")), _num(fim.get("trocas")),
            _num(ini.get("satisfacao")), _num(fim.get("satisfacao")),
            _num(ini.get("confianca")), _num(fim.get("confianca")),
            len(dias),
            _num(_mediana([r["habitos"]["satisfacao"] for r in dias])),
            _num(final.get(codigo, {}).get("sus")),
            classificar_sus(final.get(codigo, {}).get("sus")),
            _num(final.get(codigo, {}).get("nps")),
            final.get(codigo, {}).get("continuaria", ""),
        ])

    # ---------- Arquivos ----------
    gerados = [
        _escrever(pasta, "resumo.csv", ["secao", "metrica", "valor"],
                  [[s, m, v if isinstance(v, str) else _num(v, c)] for s, m, v, c in resumo]),
        _escrever(pasta, "participantes.csv", [
            "codigo", "grupo", "tempo_inicial", "tempo_final", "trocas_inicial", "trocas_final",
            "satisfacao_inicial", "satisfacao_final", "confianca_inicial", "confianca_final",
            "respostas_diarias", "satisfacao_diaria_mediana", "sus", "sus_classificacao",
            "nps_nota", "continuaria",
        ], linhas_participantes),
    ]

    if linhas_dia:
        gerados.append(_escrever(pasta, "diario_por_dia.csv", [
            "grupo", "dia_estudo", "respostas", "usou_plum_pct", "tempo_faixa_mediana",
            "trocas_mediana", "satisfacao_mediana", "confianca_mediana",
            "recomendacoes_ate_decidir_mediana", "usou_look_inteiro_pct",
            "sentido_ocasiao_mediana", "analise_correta_mediana",
        ], linhas_dia))

    print("\n================ FORMULÁRIOS ================")

    secao_atual = None

    for secao, metrica, valor, casas in resumo:

        if secao != secao_atual:
            print(f"\n[{secao}]")
            secao_atual = secao

        texto = "-" if valor is None else (
            valor if isinstance(valor, str) else (f"{valor:.{casas}f}" if isinstance(valor, float) else valor)
        )

        print(f"  {metrica}: {texto}")

    print("\nArquivos gerados:")

    for caminho in gerados:
        print(f"  - {caminho}")


if __name__ == "__main__":
    main()
