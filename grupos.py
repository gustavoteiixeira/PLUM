"""
Grupos do teste com participantes.

Uso:
    python grupos.py definir 1 --inicio 2026-10-26 --fim 2026-10-30 [--nome "Grupo 1"]
    python grupos.py listar
    python grupos.py simular PLU-XXXXXXXXXX --ligar       # só contas do grupo 0
    python grupos.py simular PLU-XXXXXXXXXX --desligar
    python grupos.py desbloquear PLU-XXXXXXXXXX           # libera as instalações da conta

O teste vale de --inicio (00:00) até --fim (23:59), no fuso do servidor.
"definir" cria o grupo ou altera o que já existe (ex.: prorrogar o fim).
Depois de "desbloquear", reinicie o backend (o bloqueio fica em memória).
"""

import argparse
import sys
from datetime import date, datetime

from sqlalchemy import func

from app.database import SessionLocal
from app.models import Convite, Grupo, Instalacao, Usuario


def _data(texto):

    try:
        return date.fromisoformat(texto)
    except ValueError:
        raise argparse.ArgumentTypeError(f"data inválida: {texto} (use AAAA-MM-DD)")


def definir(args):

    if args.inicio and args.fim and args.fim < args.inicio:
        sys.exit("❌ O fim não pode ser antes do início.")

    db = SessionLocal()

    try:

        grupo = db.get(Grupo, args.numero)

        novo = grupo is None

        if novo:
            grupo = Grupo(id=args.numero, criado_em=datetime.now())
            db.add(grupo)

        if args.nome is not None:
            grupo.nome = args.nome
        elif novo:
            grupo.nome = "Desenvolvedores" if args.numero == 0 else f"Grupo {args.numero}"

        if args.inicio is not None:
            grupo.inicio = args.inicio

        if args.fim is not None:
            grupo.fim = args.fim

        if grupo.inicio and grupo.fim and grupo.fim < grupo.inicio:
            sys.exit("❌ O fim não pode ser antes do início.")

        db.commit()

        print(f"✔ Grupo {grupo.id} {'criado' if novo else 'atualizado'}: {_periodo(grupo)}")

    finally:
        db.close()


def _periodo(grupo):

    if not grupo.inicio and not grupo.fim:
        return "sem datas"

    inicio = grupo.inicio.strftime("%d/%m/%Y") if grupo.inicio else "…"
    fim = grupo.fim.strftime("%d/%m/%Y") if grupo.fim else "…"

    return f"{inicio} a {fim}"


def _situacao(grupo, hoje):

    if grupo.fim and hoje > grupo.fim:
        return "encerrado"

    if grupo.inicio and hoje < grupo.inicio:
        return "não começou"

    if grupo.inicio or grupo.fim:
        return "em andamento"

    return "sem datas"


def listar(_args):

    hoje = date.today()

    db = SessionLocal()

    try:

        print(f"{'grupo':>5}  {'nome':<16} {'período':<25} {'situação':<13} "
              f"{'convites':>8} {'contas':>6} {'inicial':>7} {'final':>5}")

        for grupo in db.query(Grupo).order_by(Grupo.id):

            convites = db.query(func.count(Convite.id)).filter(Convite.grupo_id == grupo.id).scalar()

            contas = db.query(Usuario).filter(Usuario.grupo_id == grupo.id)

            print(
                f"{grupo.id:>5}  {(grupo.nome or '')[:16]:<16} {_periodo(grupo):<25} "
                f"{_situacao(grupo, hoje):<13} {convites:>8} {contas.count():>6} "
                f"{contas.filter(Usuario.formulario_inicial_em.isnot(None)).count():>7} "
                f"{contas.filter(Usuario.formulario_final_em.isnot(None)).count():>5}"
            )

        sem_grupo = db.query(func.count(Usuario.id)).filter(Usuario.grupo_id.is_(None)).scalar()

        if sem_grupo:
            print(f"\n{sem_grupo} conta(s) sem grupo: rode python create_tables.py para movê-las ao grupo 0")

    finally:
        db.close()


def _usuario(db, codigo):

    usuario = db.query(Usuario).filter(Usuario.codigo_recuperacao == codigo.strip().upper()).first()

    if usuario is None:
        sys.exit(f"❌ Código {codigo} não encontrado.")

    return usuario


def simular(args):

    db = SessionLocal()

    try:

        usuario = _usuario(db, args.codigo)

        if usuario.grupo_id not in (None, 0):
            sys.exit("❌ Simulação só para contas do grupo 0 (desenvolvedores).")

        usuario.simular_etapas = args.ligar

        db.commit()

        print(f"✔ Simulação {'ligada' if args.ligar else 'desligada'} para {usuario.codigo_recuperacao}")

        if args.ligar:
            print("  A conta segue as etapas do participante com as datas do grupo 0.")
            print("  Ex.: python grupos.py definir 0 --inicio 2026-10-20 --fim 2026-10-22")
            print("  Para refazer os formulários: python formularios.py limpar --codigo ...")

    finally:
        db.close()


def desbloquear(args):

    db = SessionLocal()

    try:

        usuario = _usuario(db, args.codigo)

        total = (
            db.query(Instalacao)
            .filter(Instalacao.usuario_id == usuario.id, Instalacao.bloqueada_em.isnot(None))
            .update({"bloqueada_em": None})
        )

        db.commit()

        print(f"✔ {total} instalação(ões) desbloqueada(s). Reinicie o backend para valer.")

    finally:
        db.close()


def main():

    parser = argparse.ArgumentParser(description="Grupos do teste do PLUM")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("definir", help="cria ou altera um grupo")
    p.add_argument("numero", type=int)
    p.add_argument("--inicio", type=_data)
    p.add_argument("--fim", type=_data)
    p.add_argument("--nome")
    p.set_defaults(funcao=definir)

    p = sub.add_parser("listar", help="grupos, datas e andamento")
    p.set_defaults(funcao=listar)

    p = sub.add_parser("simular", help="conta do grupo 0 segue as etapas do participante")
    p.add_argument("codigo")
    modo = p.add_mutually_exclusive_group(required=True)
    modo.add_argument("--ligar", action="store_true")
    modo.add_argument("--desligar", action="store_true")
    p.set_defaults(funcao=simular)

    p = sub.add_parser("desbloquear", help="libera as instalações bloqueadas de uma conta")
    p.add_argument("codigo")
    p.set_defaults(funcao=desbloquear)

    args = parser.parse_args()

    args.funcao(args)


if __name__ == "__main__":
    main()
