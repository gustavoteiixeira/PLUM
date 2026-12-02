"""
Lista de e-mails convidados para o teste (só eles podem criar conta).

Uso:
    python convidados.py importar grupo1.csv --grupo 1
    python convidados.py adicionar ana@exemplo.com bia@exemplo.com --grupo 1
    python convidados.py remover ana@exemplo.com
    python convidados.py listar [--grupo 1]

O arquivo pode ser:
- um CSV com uma coluna "email" (ou "e-mail"), ex.: exportado de uma planilha;
- um e-mail por linha.

Um e-mail que já estava em outro grupo é movido para o novo grupo
(a conta já criada continua no grupo antigo).
"""

import argparse
import csv
import re
import sys
from datetime import datetime
from pathlib import Path

from app.database import SessionLocal
from app.models import Convite, Grupo, Usuario


_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _ler_arquivo(caminho):

    texto = Path(caminho).read_text(encoding="utf-8-sig")

    linhas = [linha for linha in texto.splitlines() if linha.strip()]

    if not linhas:
        return []

    separador = ";" if linhas[0].count(";") > linhas[0].count(",") else ","

    cabecalho = [c.strip().lower() for c in next(csv.reader([linhas[0]], delimiter=separador))]

    coluna = next((i for i, c in enumerate(cabecalho) if c in ("email", "e-mail")), None)

    if coluna is None:
        # Sem cabeçalho: primeiro campo de cada linha
        return [next(csv.reader([l], delimiter=separador))[0] for l in linhas]

    return [
        campos[coluna]
        for campos in csv.reader(linhas[1:], delimiter=separador)
        if len(campos) > coluna
    ]


def _salvar(emails, numero_grupo):

    db = SessionLocal()

    try:

        if db.get(Grupo, numero_grupo) is None:
            sys.exit(f"❌ Grupo {numero_grupo} não existe. Crie antes: python grupos.py definir {numero_grupo} ...")

        novos = movidos = iguais = 0
        invalidos = []

        for bruto in emails:

            email = (bruto or "").strip().lower()

            if not email:
                continue

            if not _EMAIL.match(email):
                invalidos.append(bruto)
                continue

            convite = db.query(Convite).filter(Convite.email == email).first()

            if convite is None:
                db.add(Convite(email=email, grupo_id=numero_grupo, criado_em=datetime.now()))
                novos += 1

            elif convite.grupo_id != numero_grupo:
                print(f"  ↪ {email}: grupo {convite.grupo_id} → {numero_grupo}")
                convite.grupo_id = numero_grupo
                movidos += 1

            else:
                iguais += 1

        db.commit()

        print(f"✔ Grupo {numero_grupo}: {novos} novo(s), {movidos} movido(s), {iguais} já estava(m)")

        for email in invalidos:
            print(f"  ⚠ ignorado (e-mail inválido): {email}")

    finally:
        db.close()


def importar(args):

    _salvar(_ler_arquivo(args.arquivo), args.grupo)


def adicionar(args):

    _salvar(args.emails, args.grupo)


def remover(args):

    db = SessionLocal()

    try:

        for email in args.emails:

            apagados = db.query(Convite).filter(Convite.email == email.strip().lower()).delete()

            print(f"{'✔ removido' if apagados else '⚠ não encontrado'}: {email}")

        db.commit()

        print("  (contas já criadas continuam existindo)")

    finally:
        db.close()


def listar(args):

    db = SessionLocal()

    try:

        consulta = db.query(Convite).order_by(Convite.grupo_id, Convite.email)

        if args.grupo is not None:
            consulta = consulta.filter(Convite.grupo_id == args.grupo)

        convites = consulta.all()

        contas = {
            u.email: u
            for u in db.query(Usuario).filter(Usuario.email.in_([c.email for c in convites]))
        }

        print(f"{'grupo':>5}  {'e-mail':<40} {'conta':<6} {'inicial':<7}")

        for convite in convites:

            conta = contas.get(convite.email)

            print(
                f"{convite.grupo_id:>5}  {convite.email:<40} "
                f"{'sim' if conta else '-':<6} "
                f"{'sim' if conta and conta.formulario_inicial_em else '-':<7}"
            )

        print(f"\n{len(convites)} convite(s)")

    finally:
        db.close()


def main():

    parser = argparse.ArgumentParser(description="Convidados do teste do PLUM")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("importar", help="importa e-mails de um arquivo CSV/TXT")
    p.add_argument("arquivo")
    p.add_argument("--grupo", type=int, required=True)
    p.set_defaults(funcao=importar)

    p = sub.add_parser("adicionar", help="adiciona e-mails")
    p.add_argument("emails", nargs="+")
    p.add_argument("--grupo", type=int, required=True)
    p.set_defaults(funcao=adicionar)

    p = sub.add_parser("remover", help="remove convites")
    p.add_argument("emails", nargs="+")
    p.set_defaults(funcao=remover)

    p = sub.add_parser("listar", help="lista os convites")
    p.add_argument("--grupo", type=int)
    p.set_defaults(funcao=listar)

    args = parser.parse_args()

    args.funcao(args)


if __name__ == "__main__":
    main()
