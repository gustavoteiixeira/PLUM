"""
Exclusão de contas pelos pesquisadores.

Durante o teste, participantes não excluem a conta pelo app. Quando alguém
pedir a exclusão (e-mail de contato), use:

    python contas.py excluir --codigo PLU-XXXXXXXXXX
    python contas.py excluir --email pessoa@exemplo.com

Apaga a conta, as peças, as fotos, as recomendações e os aparelhos.
As métricas e os registros de formulário ficam sem identificação.
As respostas no Google Forms precisam ser apagadas à mão na planilha.
Pede confirmação antes de apagar.
"""

import argparse
import sys

from app.database import SessionLocal
from app.models import Usuario
from app.services.usuario_service import deletar_usuario


def excluir(args):

    db = SessionLocal()

    try:

        consulta = db.query(Usuario)

        if args.codigo:
            usuario = consulta.filter(Usuario.codigo_recuperacao == args.codigo.strip().upper()).first()
        else:
            usuario = consulta.filter(Usuario.email == args.email.strip().lower()).first()

        if usuario is None:
            sys.exit("❌ Conta não encontrada.")

        codigo, email, grupo = usuario.codigo_recuperacao, usuario.email, usuario.grupo_id
        pecas = len(usuario.roupas)

    finally:
        db.close()

    print(f"Conta: {codigo} | {email} | grupo {grupo} | {pecas} peça(s)")

    if input("Digite EXCLUIR para confirmar: ").strip() != "EXCLUIR":
        sys.exit("Cancelado. Nada foi apagado.")

    deletar_usuario(codigo)

    print(f"✔ Conta {codigo} excluída.")
    print("  Lembre de apagar as respostas desse código/e-mail nas planilhas dos formulários.")


def main():

    parser = argparse.ArgumentParser(description="Contas do PLUM")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("excluir", help="exclui uma conta e as fotos")
    alvo = p.add_mutually_exclusive_group(required=True)
    alvo.add_argument("--codigo")
    alvo.add_argument("--email")
    p.set_defaults(funcao=excluir)

    args = parser.parse_args()
    args.funcao(args)


if __name__ == "__main__":
    main()
