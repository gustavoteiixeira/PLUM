"""
Relatório de métricas do PLUM (para o TCC).

Uso:
    python relatorio_metricas.py                      # participantes (todos os grupos, menos o 0)
    python relatorio_metricas.py --grupo 1            # só o grupo 1
    python relatorio_metricas.py --grupo 1 2          # grupos 1 e 2 juntos
    python relatorio_metricas.py --desde 2026-10-26 --ate 2026-10-30
    python relatorio_metricas.py --todos              # inclui o grupo 0 (desenvolvedores)

Mostra o resumo no terminal e gera, em relatorios/<filtro>/:
- metricas_ia.csv        : todos os registros (1 linha por operação de IA);
- sessoes.csv            : sessões de recomendação (pedidos com < 30 min entre si);
- resumo.csv             : os números do resumo (inclui o resumo por modelo);
- formularios_diarios.csv: taxa de resposta do formulário diário por grupo e dia;
- dispositivos.csv       : aparelhos usados.

Os CSV usam ";" e vírgula decimal (abrem direto no Excel em português)
e trazem o código PLU e o grupo, para cruzar com os formulários
(ver analisar_formularios.py).
"""

import argparse
import csv
import statistics
from collections import defaultdict
from datetime import date, timedelta

from app.core.config import PASTA_RELATORIOS
from app.database import SessionLocal
from app.models import Dispositivo, Grupo, MetricaIA, Recomendacao, RespostaFormulario, Usuario


# Preenchidos em carregar()
GENEROS_POR_USUARIO = {}
GRUPO_POR_USUARIO = {}
DISPOSITIVOS = []

# Pedidos com intervalo maior que isso começam uma nova sessão
INTERVALO_SESSAO = timedelta(minutes=30)


# ==========================
# Utilidades
# ==========================

def _num(valor, casas=1):
    """Número com vírgula decimal (Excel pt-BR). Vazio se None."""

    if valor is None:
        return ""

    if isinstance(valor, bool):
        return "sim" if valor else "não"

    if isinstance(valor, int):
        return str(valor)

    return f"{valor:.{casas}f}".replace(".", ",")


def _p95(valores):

    if not valores:
        return None

    ordenados = sorted(valores)

    indice = max(0, round(0.95 * len(ordenados)) - 1)

    return ordenados[indice]


def _estatisticas(valores):
    """(média, mediana, p95) ignorando vazios."""

    valores = [v for v in valores if v is not None]

    if not valores:
        return None, None, None

    return statistics.mean(valores), statistics.median(valores), _p95(valores)


def _pct(parte, total):

    return 100 * parte / total if total else None


def _escrever_csv(pasta, nome, cabecalho, linhas):

    pasta.mkdir(parents=True, exist_ok=True)

    caminho = pasta / nome

    # utf-8-sig: o Excel reconhece os acentos
    with caminho.open("w", newline="", encoding="utf-8-sig") as arquivo:

        escritor = csv.writer(arquivo, delimiter=";")

        escritor.writerow(cabecalho)

        escritor.writerows(linhas)

    return caminho


# ==========================
# Filtros
# ==========================

def _data(texto):

    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(f"data inválida: {texto} (use AAAA-MM-DD)")


def _argumentos():

    parser = argparse.ArgumentParser(description="Relatório de métricas do PLUM")
    parser.add_argument("--grupo", type=int, nargs="+", help="um ou mais grupos (ex.: --grupo 1 2)")
    parser.add_argument("--desde", type=_data, help="a partir deste dia (AAAA-MM-DD)")
    parser.add_argument("--ate", type=_data, help="até este dia, inclusive (AAAA-MM-DD)")
    parser.add_argument("--todos", action="store_true",
                        help="inclui o grupo 0 (desenvolvedores) e registros sem grupo")
    return parser.parse_args()


def _descricao(args):
    """(texto para o terminal, nome da pasta de saída)."""

    if args.grupo:
        texto = "grupo(s) " + ", ".join(map(str, args.grupo))
        pasta = "grupo" + "-".join(map(str, args.grupo))
    elif args.todos:
        texto, pasta = "todos (inclui desenvolvedores)", "todos"
    else:
        texto, pasta = "participantes (grupos diferentes de 0)", "participantes"

    if args.desde or args.ate:
        texto += f" | de {args.desde or '…'} até {args.ate or '…'}"
        pasta += f"_{args.desde or 'inicio'}_{args.ate or 'fim'}"

    return texto, pasta


def _grupo_aceito(grupo_id, args):

    if args.grupo:
        return grupo_id in args.grupo

    if args.todos:
        return True

    return grupo_id not in (None, 0)


def _data_aceita(momento, args):

    if momento is None:
        return False

    if args.desde and momento.date() < args.desde:
        return False

    if args.ate and momento.date() > args.ate:
        return False

    return True


# ==========================
# Carga dos dados
# ==========================

def carregar(args):

    db = SessionLocal()

    try:

        usuarios = db.query(Usuario).all()

        codigos = {u.id: u.codigo_recuperacao for u in usuarios}

        # Nunca nome nem e-mail: só código PLU, grupo e gênero
        global GENEROS_POR_USUARIO, GRUPO_POR_USUARIO, DISPOSITIVOS

        GENEROS_POR_USUARIO = {u.id: u.genero or "" for u in usuarios}

        GRUPO_POR_USUARIO = {u.id: u.grupo_id for u in usuarios}

        grupos = {g.id: g for g in db.query(Grupo).all()}

        metricas = [
            m for m in db.query(MetricaIA).order_by(MetricaIA.criado_em)
            if _grupo_aceito(m.grupo_id, args) and _data_aceita(m.criado_em, args)
        ]

        recomendacoes = [
            r for r in db.query(Recomendacao).order_by(Recomendacao.criado_em)
            if _grupo_aceito(GRUPO_POR_USUARIO.get(r.usuario_id), args)
            and _data_aceita(r.criado_em, args)
        ]

        respostas = [
            r for r in db.query(RespostaFormulario).order_by(RespostaFormulario.recebido_em)
            if _grupo_aceito(r.grupo_id, args) and _data_aceita(r.recebido_em, args)
        ]

        usuarios_filtrados = [u for u in usuarios if _grupo_aceito(u.grupo_id, args)]

        DISPOSITIVOS = [
            d for d in db.query(Dispositivo).all()
            if _grupo_aceito(GRUPO_POR_USUARIO.get(d.usuario_id), args)
        ]

        # Desacopla da sessão do banco
        db.expunge_all()

        return codigos, grupos, metricas, recomendacoes, respostas, usuarios_filtrados

    finally:

        db.close()


# ==========================
# Resumo por tipo
# ==========================

def resumo(metricas, recomendacoes=()):

    linhas = []

    def add(grupo, metrica, valor, casas=1):
        linhas.append((grupo, metrica, valor, casas))

    for tipo in ("preview", "analise_peca", "recomendacao"):

        grupo = [m for m in metricas if m.tipo == tipo]

        if not grupo:
            continue

        ok = [m for m in grupo if m.sucesso]

        add(tipo, "total", len(grupo))
        add(tipo, "sucesso", len(ok))
        add(tipo, "falhas", len(grupo) - len(ok))
        add(tipo, "taxa de sucesso (%)", _pct(len(ok), len(grupo)))

        recusados = sum(1 for m in grupo if m.erro == "ServidorOcupadoError")

        if recusados:
            add(tipo, "recusados por servidor ocupado (fila cheia/espera longa)", recusados)

        for campo, nome in (
            ("tempo_fila_ms", "espera na fila (s)"),
            ("tempo_rembg_ms", "tempo tratamento imagem (s)"),
            ("tempo_gemini_ms", "tempo Gemini (s)"),
            ("tempo_total_ms", "tempo total (s)"),
        ):
            media, mediana, p95 = _estatisticas(
                [getattr(m, campo) / 1000 if getattr(m, campo) is not None else None for m in ok]
            )

            if media is None:
                continue

            add(tipo, f"{nome} - média", media, 2)
            add(tipo, f"{nome} - mediana", mediana, 2)
            add(tipo, f"{nome} - p95", p95, 2)

        if tipo != "preview":
            linhas.extend(_tokens(tipo, grupo))
            linhas.extend(_resiliencia(tipo, grupo))

    # Recomendações separadas: geraram look x não geraram
    recs = [m for m in metricas if m.tipo == "recomendacao"]

    for nome, filtro in (
        ("recomendacao - gerou look", lambda m: m.sucesso and m.tipo_resposta == "look"),
        ("recomendacao - não gerou look", lambda m: m.sucesso and m.tipo_resposta != "look"),
        ("recomendacao - falhou", lambda m: not m.sucesso),
    ):
        grupo = [m for m in recs if filtro(m)]

        if not grupo:
            continue

        add(nome, "total", len(grupo))

        if nome == "recomendacao - gerou look":

            medidos = [m for m in grupo if m.look_repetido is not None]

            if medidos:
                add(nome, "looks repetidos do histórico (%)",
                    _pct(sum(1 for m in medidos if m.look_repetido), len(medidos)))

            corrigidos = [m for m in grupo if m.correcoes_look is not None]

            if corrigidos:
                add(nome, "looks que precisaram de correção (%)",
                    _pct(sum(1 for m in corrigidos if m.correcoes_look), len(corrigidos)))
                add(nome, "correções por look - média",
                    statistics.mean(m.correcoes_look for m in corrigidos), 2)

        linhas.extend(_tokens(nome, grupo))

    for tipo_resposta in ("resposta", "fora_do_tema"):

        qtd = sum(1 for m in recs if m.sucesso and m.tipo_resposta == tipo_resposta)

        if qtd:
            add("recomendacao - não gerou look", f"tipo {tipo_resposta}", qtd)

    # Prévias por peça e verso
    previews_ok = sum(1 for m in metricas if m.tipo == "preview" and m.sucesso)

    analises_ok = [m for m in metricas if m.tipo == "analise_peca" and m.sucesso]

    if analises_ok:

        add("analise_peca", "prévias por peça analisada", previews_ok / len(analises_ok), 2)

        add(
            "analise_peca",
            "com verso (%)",
            _pct(sum(1 for m in analises_ok if m.com_verso), len(analises_ok))
        )

    linhas.extend(_por_modelo(metricas))

    # Avaliações dos looks (👎 automático = saiu do chat sem avaliar)
    if recomendacoes:

        total = len(recomendacoes)
        gostei = sum(1 for r in recomendacoes if r.avaliacao is True)
        nao_gostei = sum(1 for r in recomendacoes if r.avaliacao is False and not r.avaliacao_automatica)
        automaticas = sum(1 for r in recomendacoes if r.avaliacao is False and r.avaliacao_automatica)
        sem_avaliacao = sum(1 for r in recomendacoes if r.avaliacao is None)

        add("avaliacoes", "looks gerados", total)
        add("avaliacoes", "👍 gostei", gostei)
        add("avaliacoes", "👎 não gostei (escolhido)", nao_gostei)
        add("avaliacoes", "👎 automático (saiu sem avaliar)", automaticas)
        add("avaliacoes", "sem avaliação (app fechado)", sem_avaliacao)
        add("avaliacoes", "aprovação real (%) = 👍 / (👍 + 👎 escolhido)", _pct(gostei, gostei + nao_gostei))
        add("avaliacoes", "abandono sem avaliar (%)", _pct(automaticas + sem_avaliacao, total))

        # Personalização: a aprovação sobe conforme o usuário acumula 👍?
        # (só looks gerados depois que a métrica passou a existir)
        for rotulo, minimo, maximo in FAIXAS_PERSONALIZACAO:

            faixa = [
                r for r in recomendacoes
                if r.looks_aprovados_antes is not None
                and minimo <= r.looks_aprovados_antes <= maximo
            ]

            if not faixa:
                continue

            gostei_f = sum(1 for r in faixa if r.avaliacao is True)
            nao_gostei_f = sum(
                1 for r in faixa if r.avaliacao is False and not r.avaliacao_automatica
            )

            grupo = f"personalizacao - {rotulo}"

            add(grupo, "looks gerados", len(faixa))
            add(grupo, "👍 gostei", gostei_f)
            add(grupo, "👎 não gostei (escolhido)", nao_gostei_f)
            add(grupo, "aprovação real (%)", _pct(gostei_f, gostei_f + nao_gostei_f))

    return linhas


# Faixas de looks 👍 que o usuário já tinha quando o look foi gerado
FAIXAS_PERSONALIZACAO = (
    ("0 looks aprovados antes", 0, 0),
    ("1 a 2 looks aprovados antes", 1, 2),
    ("3 a 5 looks aprovados antes", 3, 5),
    ("6 ou mais looks aprovados antes", 6, 10**9),
)


def _tokens(grupo_nome, grupo):

    linhas = []

    com_tokens = [m for m in grupo if m.tokens_entrada is not None]

    if not com_tokens:
        return linhas

    for campo, nome in (
        ("tokens_entrada", "tokens entrada"),
        ("tokens_cache", "tokens em cache"),
        ("tokens_saida", "tokens saída"),
        ("tokens_raciocinio", "tokens raciocínio"),
    ):
        valores = [getattr(m, campo) or 0 for m in com_tokens]

        linhas.append((grupo_nome, f"{nome} - média", statistics.mean(valores), 0))
        linhas.append((grupo_nome, f"{nome} - total", sum(valores), 0))

    entrada = sum(m.tokens_entrada or 0 for m in com_tokens)
    cache = sum(m.tokens_cache or 0 for m in com_tokens)

    linhas.append((grupo_nome, "entrada vinda do cache (%)", _pct(cache, entrada), 1))

    return linhas


def _resiliencia(grupo_nome, grupo):
    """Limite da camada gratuita, novas tentativas, modelo reserva e motivos de falha."""

    linhas = []

    com_limite = sum(1 for m in grupo if m.erros_limite)

    if com_limite:
        linhas.append((grupo_nome, "operações que receberam 429 (limite)", com_limite, 0))
        linhas.append((grupo_nome, "respostas 429 - total", sum(m.erros_limite or 0 for m in grupo), 0))

    repetidas = sum(1 for m in grupo if (m.tentativas_ia or 0) > 1)

    if repetidas:
        linhas.append((grupo_nome, "operações com nova tentativa", repetidas, 0))

    reserva = [m for m in grupo if m.usou_reserva]

    if reserva:
        linhas.append((grupo_nome, "respondidas pelo modelo reserva", len(reserva), 0))
        linhas.append((grupo_nome, "salvas pelo modelo reserva (%)",
                       _pct(sum(1 for m in reserva if m.sucesso), len(reserva)), 1))

    motivos = defaultdict(int)

    for m in grupo:
        if not m.sucesso:
            motivos[m.motivo_erro or m.erro or "desconhecido"] += 1

    for motivo, qtd in sorted(motivos.items(), key=lambda par: -par[1]):
        linhas.append((grupo_nome, f"falha: {motivo}", qtd, 0))

    return linhas


def _por_modelo(metricas):
    """Mesmas medidas, separadas pelo modelo do Gemini que respondeu."""

    linhas = []

    for tipo in ("analise_peca", "recomendacao"):

        por_modelo = defaultdict(list)

        for m in metricas:
            if m.tipo == tipo and m.modelo:
                por_modelo[m.modelo].append(m)

        for modelo, grupo in sorted(por_modelo.items()):

            nome = f"modelo {modelo} - {tipo}"

            ok = [m for m in grupo if m.sucesso]

            linhas.append((nome, "total", len(grupo), 0))
            linhas.append((nome, "taxa de sucesso (%)", _pct(len(ok), len(grupo)), 1))

            media, mediana, p95 = _estatisticas(
                [m.tempo_gemini_ms / 1000 if m.tempo_gemini_ms is not None else None for m in ok]
            )

            if media is not None:
                linhas.append((nome, "tempo Gemini (s) - média", media, 2))
                linhas.append((nome, "tempo Gemini (s) - mediana", mediana, 2))
                linhas.append((nome, "tempo Gemini (s) - p95", p95, 2))

            for campo, rotulo in (
                ("tokens_entrada", "tokens entrada - média"),
                ("tokens_saida", "tokens saída - média"),
                ("tokens_raciocinio", "tokens raciocínio - média"),
            ):
                valores = [getattr(m, campo) for m in ok if getattr(m, campo) is not None]

                if valores:
                    linhas.append((nome, rotulo, statistics.mean(valores), 0))

            if tipo == "recomendacao":

                looks = [m for m in ok if m.tipo_resposta == "look" and m.correcoes_look is not None]

                if looks:
                    linhas.append((nome, "looks com correção (%)",
                                   _pct(sum(1 for m in looks if m.correcoes_look), len(looks)), 1))

    return linhas


# ==========================
# Formulários diários
# ==========================

def formularios(respostas, usuarios, grupos):
    """
    Taxa de resposta por grupo e dia do estudo.
    Base = participantes do grupo que fizeram o formulário inicial.
    """

    base = defaultdict(set)

    for u in usuarios:
        if u.formulario_inicial_em:
            base[u.grupo_id].add(u.id)

    respondentes = defaultdict(set)

    for r in respostas:
        if r.tipo == "diario" and r.usuario_id is not None and r.dia:
            respondentes[(r.grupo_id, r.dia)].add(r.usuario_id)

    linhas_csv = []
    linhas_resumo = []

    for grupo_id in sorted(base, key=lambda g: (g is None, g)):

        grupo = grupos.get(grupo_id)

        participantes = len(base[grupo_id])

        finais = sum(1 for u in usuarios if u.grupo_id == grupo_id and u.formulario_final_em)

        nome = f"formularios - grupo {grupo_id}"

        linhas_resumo.append((nome, "fizeram o formulário inicial", participantes, 0))
        linhas_resumo.append((nome, "fizeram o formulário final", finais, 0))
        linhas_resumo.append((nome, "formulário final (%)", _pct(finais, participantes), 1))

        total_dias = (grupo.fim - grupo.inicio).days + 1 if grupo and grupo.inicio and grupo.fim else None

        dias = range(1, total_dias + 1) if total_dias else sorted(
            {dia for (g, dia) in respondentes if g == grupo_id}
        )

        taxas = []

        for dia in dias:

            qtd = len(respondentes.get((grupo_id, dia), ()))

            taxa = _pct(qtd, participantes)

            taxas.append(taxa)

            linhas_csv.append([grupo_id, dia, participantes, qtd, _num(taxa)])

        if taxas:
            linhas_resumo.append((nome, "resposta do diário por dia (%) - média",
                                  statistics.mean(t or 0 for t in taxas), 1))

    return linhas_resumo, linhas_csv


# ==========================
# Sessões de recomendação
# ==========================

def sessoes(metricas, recomendacoes, codigos, grupos):
    """
    Sessão = pedidos de recomendação do mesmo usuário com menos de
    INTERVALO_SESSAO entre um e outro.

    - espera pela IA: soma dos tempos de resposta dos pedidos;
    - duração: do início do 1º pedido até o 1º 👍 da sessão
      (ou até a última resposta, se não houve 👍);
    - dia do estudo: pela data de início do grupo (ou pelo 1º uso, sem datas).
    """

    # Primeiro uso de cada usuário: base do "dia do estudo" sem datas de grupo
    primeiro_uso = {}

    for m in metricas:
        if m.usuario_id is not None:
            primeiro_uso.setdefault(m.usuario_id, m.criado_em)

    pedidos_por_usuario = defaultdict(list)

    for m in metricas:
        if m.tipo == "recomendacao" and m.usuario_id is not None:
            pedidos_por_usuario[m.usuario_id].append(m)

    recs_por_usuario = defaultdict(list)

    for r in recomendacoes:
        recs_por_usuario[r.usuario_id].append(r)

    resultado = []

    for usuario_id, pedidos in pedidos_por_usuario.items():

        grupo = grupos.get(GRUPO_POR_USUARIO.get(usuario_id))

        base_dia = grupo.inicio if grupo and grupo.inicio else primeiro_uso[usuario_id].date()

        blocos = []

        for pedido in pedidos:

            # criado_em é gravado no fim do pedido
            inicio = pedido.criado_em - timedelta(milliseconds=pedido.tempo_total_ms or 0)

            if blocos and inicio - blocos[-1]["fim"] <= INTERVALO_SESSAO:
                blocos[-1]["pedidos"].append(pedido)
                blocos[-1]["fim"] = pedido.criado_em
            else:
                blocos.append({"inicio": inicio, "fim": pedido.criado_em, "pedidos": [pedido]})

        for numero, bloco in enumerate(blocos, start=1):

            inicio, fim_respostas = bloco["inicio"], bloco["fim"]

            # 👍 dados para looks desta sessão, até INTERVALO_SESSAO depois da última resposta.
            # (hora do 👍, hora em que o look curtido foi gerado)
            likes = sorted(
                (r.avaliado_em, r.criado_em)
                for r in recs_por_usuario[usuario_id]
                if r.avaliacao is True
                and r.avaliado_em is not None
                and inicio <= r.criado_em <= fim_respostas + timedelta(seconds=1)
                and r.avaliado_em <= fim_respostas + INTERVALO_SESSAO
            )

            fim = likes[0][0] if likes else fim_respostas

            pedidos_bloco = bloco["pedidos"]

            # Pedidos até o que GEROU o primeiro look curtido (inclusive).
            # O registro da recomendação é salvo logo após a métrica do pedido.
            ate_like = (
                sum(1 for p in pedidos_bloco if p.criado_em <= likes[0][1] + timedelta(seconds=1))
                if likes else None
            )

            resultado.append({
                "codigo": codigos.get(usuario_id, ""),
                "grupo": GRUPO_POR_USUARIO.get(usuario_id),
                "genero": GENEROS_POR_USUARIO.get(usuario_id, ""),
                "sessao": numero,
                "dia_estudo": (inicio.date() - base_dia).days + 1,
                "inicio": inicio.strftime("%Y-%m-%d %H:%M:%S"),
                "pedidos": len(pedidos_bloco),
                "pedidos_com_look": sum(1 for p in pedidos_bloco if p.sucesso and p.tipo_resposta == "look"),
                "pedidos_ate_like": ate_like,
                "espera_ia_s": sum((p.tempo_total_ms or 0) for p in pedidos_bloco) / 1000,
                "duracao_s": (fim - inicio).total_seconds(),
                "terminou_em_like": bool(likes),
            })

    resultado.sort(key=lambda s: (s["codigo"], s["sessao"]))

    return resultado


# ==========================
# Saída
# ==========================

def _imprimir_resumo(linhas_resumo):

    print("\n================ RESUMO ================\n")

    # Agrupa (mantendo a ordem em que cada grupo aparece)
    por_grupo = {}

    for grupo, metrica, valor, casas in linhas_resumo:
        por_grupo.setdefault(grupo, []).append((metrica, valor, casas))

    for grupo, itens in por_grupo.items():

        print(f"\n[{grupo}]")

        for metrica, valor, casas in itens:

            texto = "-" if valor is None else (f"{valor:.{casas}f}" if isinstance(valor, float) else valor)

            print(f"  {metrica}: {texto}")


def main():

    args = _argumentos()

    texto_filtro, nome_pasta = _descricao(args)

    pasta = PASTA_RELATORIOS / nome_pasta

    print(f"\nFiltro: {texto_filtro}")

    codigos, grupos, metricas, recomendacoes, respostas, usuarios = carregar(args)

    if not metricas and not respostas:
        print("Nenhuma métrica registrada para este filtro.")
        if not args.todos and not args.grupo:
            print("Dica: antes dos testes só há dados do grupo 0; use --todos para incluí-los.")
        return

    # Nunca exporta nome nem e-mail: só código PLU, grupo e gênero

    # ---------- Resumo ----------
    linhas_resumo = resumo(metricas, recomendacoes)

    resumo_formularios, linhas_formularios = formularios(respostas, usuarios, grupos)

    linhas_resumo.extend(resumo_formularios)

    _imprimir_resumo(linhas_resumo)

    # ---------- Sessões ----------
    lista_sessoes = sessoes(metricas, recomendacoes, codigos, grupos)

    if lista_sessoes:

        print("\n================ SESSÕES DE RECOMENDAÇÃO ================\n")

        com_like = [s for s in lista_sessoes if s["terminou_em_like"]]

        espera, _, _ = _estatisticas([s["espera_ia_s"] for s in lista_sessoes])
        duracao, duracao_med, _ = _estatisticas([s["duracao_s"] for s in lista_sessoes])

        print(f"  sessões: {len(lista_sessoes)}  (terminaram em 👍: {len(com_like)})")
        print(f"  pedidos por sessão (média): {statistics.mean(s['pedidos'] for s in lista_sessoes):.2f}")

        if com_like:
            print(f"  pedidos até o 👍 (média): {statistics.mean(s['pedidos_ate_like'] for s in com_like):.2f}")

        print(f"  espera pela IA por sessão (média): {espera:.1f} s")
        print(f"  duração da sessão: média {duracao:.1f} s | mediana {duracao_med:.1f} s")

        if duracao:
            print(f"  parcela da sessão esperando a IA: {100 * espera / duracao:.0f}%")

    # ---------- Usuários ----------
    com_metricas = {m.usuario_id for m in metricas if m.usuario_id is not None}

    anonimos = sum(1 for m in metricas if m.usuario_id is None)

    print(f"\n  usuários com métricas: {len(com_metricas)}  (registros de contas excluídas: {anonimos})")

    # ---------- Participantes e aparelhos ----------
    ids_participantes = {u.id for u in usuarios}

    if ids_participantes or DISPOSITIVOS:

        print("\n================ PARTICIPANTES E APARELHOS ================\n")

        contagem_genero = defaultdict(int)

        for usuario_id in ids_participantes:
            contagem_genero[GENEROS_POR_USUARIO.get(usuario_id) or "(não informado)"] += 1

        print("  gênero: " + ", ".join(f"{g}: {q}" for g, q in sorted(contagem_genero.items())))

        if DISPOSITIVOS:

            reais = sum(1 for d in DISPOSITIVOS if d.celular_real)

            print(f"  aparelhos registrados: {len(DISPOSITIVOS)} "
                  f"(celulares reais: {reais}, emuladores: {len(DISPOSITIVOS) - reais})")
            print(f"  usuários com aparelho registrado: {len({d.usuario_id for d in DISPOSITIVOS})}")

            for titulo, chave in (
                ("marcas", lambda d: d.marca or d.fabricante or "?"),
                ("modelos", lambda d: f"{d.marca or ''} {d.modelo or '?'}".strip()),
                ("sistemas", lambda d: f"{d.sistema or '?'} {d.versao_sistema or ''}".strip()),
            ):
                contagem = defaultdict(int)
                for d in DISPOSITIVOS:
                    contagem[chave(d)] += 1
                print(f"  {titulo}: " + ", ".join(f"{k} ({q})" for k, q in sorted(contagem.items(), key=lambda par: -par[1])))

    # ---------- CSV ----------
    gerados = []

    gerados.append(_escrever_csv(
        pasta,
        "metricas_ia.csv",
        [
            "codigo", "grupo", "genero", "data_hora", "tipo", "sucesso", "erro", "tipo_resposta",
            "com_verso", "look_repetido", "modelo", "tempo_fila_ms", "tempo_rembg_ms", "tempo_gemini_ms",
            "tempo_total_ms", "tokens_entrada", "tokens_cache", "tokens_saida",
            "tokens_raciocinio", "motivo_erro", "tentativas_ia", "erros_limite", "usou_reserva",
            "correcoes_look", "tamanho_guarda_roupa", "looks_aprovados",
        ],
        [
            [
                codigos.get(m.usuario_id, ""),
                _num(m.grupo_id),
                GENEROS_POR_USUARIO.get(m.usuario_id, ""),
                m.criado_em.strftime("%Y-%m-%d %H:%M:%S"),
                m.tipo, _num(m.sucesso), m.erro or "", m.tipo_resposta or "",
                _num(m.com_verso), _num(m.look_repetido), m.modelo or "",
                _num(m.tempo_fila_ms), _num(m.tempo_rembg_ms), _num(m.tempo_gemini_ms), _num(m.tempo_total_ms),
                _num(m.tokens_entrada), _num(m.tokens_cache), _num(m.tokens_saida),
                _num(m.tokens_raciocinio), m.motivo_erro or "", _num(m.tentativas_ia),
                _num(m.erros_limite), _num(m.usou_reserva), _num(m.correcoes_look),
                _num(m.tamanho_guarda_roupa), _num(m.looks_aprovados),
            ]
            for m in metricas
        ]
    ))

    gerados.append(_escrever_csv(
        pasta,
        "sessoes.csv",
        [
            "codigo", "grupo", "genero", "sessao", "dia_estudo", "inicio", "pedidos", "pedidos_com_look",
            "pedidos_ate_like", "espera_ia_s", "duracao_s", "terminou_em_like",
        ],
        [
            [
                s["codigo"], _num(s["grupo"]), s["genero"], s["sessao"], s["dia_estudo"], s["inicio"],
                s["pedidos"], s["pedidos_com_look"], _num(s["pedidos_ate_like"]),
                _num(s["espera_ia_s"]), _num(s["duracao_s"]), _num(s["terminou_em_like"]),
            ]
            for s in lista_sessoes
        ]
    ))

    gerados.append(_escrever_csv(
        pasta,
        "resumo.csv",
        ["grupo", "metrica", "valor"],
        [[g, m, _num(v, c)] for g, m, v, c in linhas_resumo]
    ))

    if linhas_formularios:
        gerados.append(_escrever_csv(
            pasta,
            "formularios_diarios.csv",
            ["grupo", "dia_estudo", "participantes", "responderam", "taxa_resposta_pct"],
            linhas_formularios
        ))

    if DISPOSITIVOS:
        gerados.append(_escrever_csv(
            pasta,
            "dispositivos.csv",
            ["codigo", "grupo", "genero", "celular_real", "marca", "fabricante", "modelo", "sistema",
             "versao_sistema", "tipo", "versao_app", "primeiro_acesso", "ultimo_acesso"],
            [
                [
                    codigos.get(d.usuario_id, ""), _num(GRUPO_POR_USUARIO.get(d.usuario_id)),
                    GENEROS_POR_USUARIO.get(d.usuario_id, ""),
                    _num(d.celular_real), d.marca or "", d.fabricante or "", d.modelo or "",
                    d.sistema or "", d.versao_sistema or "", d.tipo or "", d.versao_app or "",
                    d.primeiro_acesso.strftime("%Y-%m-%d %H:%M:%S"),
                    d.ultimo_acesso.strftime("%Y-%m-%d %H:%M:%S"),
                ]
                for d in DISPOSITIVOS
            ]
        ))

    print("\nArquivos gerados:")

    for caminho in gerados:
        print(f"  - {caminho}")


if __name__ == "__main__":
    main()
