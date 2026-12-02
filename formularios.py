"""
Formulários do Google Forms (inicial, diário e final).

Uso:
    python formularios.py status --codigo PLU-XXXXXXXXXX
    python formularios.py marcar --codigo PLU-XXXXXXXXXX --tipo inicial
    python formularios.py marcar --codigo PLU-XXXXXXXXXX --tipo diario --dia 2
    python formularios.py limpar --codigo PLU-XXXXXXXXXX     # só grupo 0 (simulação)
    python formularios.py links                              # links de exemplo

"marcar" faz o mesmo que o aviso do Apps Script: use quando o aviso falhar
(ex.: a pessoa alterou o código no formulário) ou no teste local, em que o
Google não consegue acessar o backend do seu computador.
"""

import argparse
import json
import sys

from app.database import SessionLocal
from app.models import RespostaFormulario, Usuario
from app.services.participacao_service import (
    LINKS_FORM,
    TIPOS_FORMULARIO,
    montar_link,
    registrar_resposta,
    situacao_participante
)


def status(args):

    dados = situacao_participante(args.codigo.strip().upper())

    if dados is None:
        sys.exit(f"❌ Código {args.codigo} não encontrado.")

    print(json.dumps(dados, ensure_ascii=False, indent=2))


def marcar(args):

    registrado, motivo = registrar_resposta(
        args.tipo,
        args.codigo,
        dia=args.dia,
        conferir_email=False
    )

    if not registrado:
        sys.exit(f"❌ Não registrado: {motivo}")

    print(f"✔ Formulário {args.tipo} registrado para {args.codigo.strip().upper()}")


def limpar(args):

    db = SessionLocal()

    try:

        usuario = db.query(Usuario).filter(
            Usuario.codigo_recuperacao == args.codigo.strip().upper()
        ).first()

        if usuario is None:
            sys.exit(f"❌ Código {args.codigo} não encontrado.")

        if usuario.grupo_id not in (None, 0):
            sys.exit("❌ Só contas do grupo 0 (os dados dos participantes são da pesquisa).")

        usuario.formulario_inicial_em = None
        usuario.formulario_final_em = None

        apagadas = db.query(RespostaFormulario).filter(
            RespostaFormulario.usuario_id == usuario.id
        ).delete()

        db.commit()

        print(f"✔ Formulários zerados ({apagadas} resposta(s) apagada(s))")

    finally:
        db.close()


def links(_args):

    for tipo, base in LINKS_FORM.items():

        if not base:
            print(f"{tipo:<8} ⚠ FORM_{tipo.upper()}_URL não configurado no .env")
            continue

        print(f"{tipo:<8} {montar_link(base, 'PLU-ABCDE12345', 'ana@exemplo.com', 2)}")


def main():

    parser = argparse.ArgumentParser(description="Formulários do teste do PLUM")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("status", help="etapa da conta e links dos formulários")
    p.add_argument("--codigo", required=True)
    p.set_defaults(funcao=status)

    p = sub.add_parser("marcar", help="registra uma resposta manualmente")
    p.add_argument("--codigo", required=True)
    p.add_argument("--tipo", choices=TIPOS_FORMULARIO, required=True)
    p.add_argument("--dia", type=int)
    p.set_defaults(funcao=marcar)

    p = sub.add_parser("limpar", help="zera os formulários de uma conta do grupo 0")
    p.add_argument("--codigo", required=True)
    p.set_defaults(funcao=limpar)

    p = sub.add_parser("links", help="mostra os links com valores de exemplo")
    p.set_defaults(funcao=links)

    args = parser.parse_args()

    args.funcao(args)


if __name__ == "__main__":
    main()
