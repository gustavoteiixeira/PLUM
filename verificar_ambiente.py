"""
Confere se o servidor está pronto para os testes com participantes.

Uso (na VM, depois do deploy, e antes de cada grupo):
    python verificar_ambiente.py
    python verificar_ambiente.py --url https://plum-tcc.duckdns.org   # testa também o HTTPS
    python verificar_ambiente.py --gemini                             # testa os 2 modelos (2 requisições)

Mostra ✅ (ok), ⚠️ (atenção) e ❌ (precisa corrigir). Sai com código 1 se houver ❌.
Não mostra nenhum segredo (chaves, senhas, tokens).
"""

import argparse
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from urllib.parse import parse_qsl, urlsplit

from app.core import config


resultado = {"erro": 0, "aviso": 0}


def ok(texto):
    print(f"  ✅ {texto}")


def aviso(texto):
    resultado["aviso"] += 1
    print(f"  ⚠️  {texto}")


def erro(texto):
    resultado["erro"] += 1
    print(f"  ❌ {texto}")


def secao(titulo):
    print(f"\n[{titulo}]")


# ==========================
# Verificações
# ==========================

def conferir_env():

    secao("Arquivo .env")

    if (config.RAIZ_PROJETO / ".env").is_file():
        ok(".env encontrado na raiz do projeto")
    else:
        aviso(".env não encontrado (usando só variáveis do sistema)")

    for nome in ("DATABASE_URL", "GEMINI_API_KEY", "EMAIL_REMETENTE", "EMAIL_SENHA_APP"):
        if getattr(config, nome):
            ok(f"{nome} preenchido")
        else:
            erro(f"{nome} vazio")

    if len(config.EMAIL_SENHA_APP or "") not in (0, 16):
        aviso("EMAIL_SENHA_APP não tem 16 letras (a senha de app do Gmail tem 16)")


def conferir_url():

    secao("Endereço público (APP_URL)")

    definido = os.getenv("APP_URL", "").strip()

    if not definido:
        erro(f"APP_URL não definido: as imagens usariam {config.APP_URL}")
    elif not definido.startswith("https://"):
        erro(f"APP_URL sem HTTPS: {definido} (o APK não aceita HTTP)")
    elif urlsplit(definido).port:
        aviso(f"APP_URL com porta ({definido}): na VM, o Caddy atende na 443, sem porta")
    else:
        ok(f"APP_URL = {definido}")


def conferir_gemini():

    secao("Gemini")

    ok(f"análise: {config.GEMINI_MODEL_ANALISE}")
    ok(f"recomendação: {config.GEMINI_MODEL_RECOMENDACAO}")

    if config.GEMINI_MODEL_ANALISE == config.GEMINI_MODEL_RECOMENDACAO:
        aviso("os dois modelos são iguais: o modelo reserva não ajuda com a quota")

    if not config.GEMINI_USAR_RESERVA:
        aviso("GEMINI_USAR_RESERVA=false: sem plano B quando a quota acabar")


def conferir_teste():

    secao("Teste com participantes")

    if config.EXIGIR_CONVITE:
        ok("EXIGIR_CONVITE=true (só convidados criam conta)")
    else:
        erro("EXIGIR_CONVITE=false: qualquer pessoa consegue criar conta")

    if config.EXIGIR_INSTALACAO:
        ok("EXIGIR_INSTALACAO=true")
    else:
        aviso("EXIGIR_INSTALACAO=false: ligue depois que todos instalarem o APK")

    exemplos = {"PLU-TESTE00001", "teste@exemplo.com"}

    for tipo, base in (
        ("INICIAL", config.FORM_INICIAL_URL),
        ("DIARIO", config.FORM_DIARIO_URL),
        ("FINAL", config.FORM_FINAL_URL),
    ):
        if not base:
            erro(f"FORM_{tipo}_URL vazio")
            continue

        valores = {v for _, v in parse_qsl(urlsplit(base).query)}

        faltando = sorted(exemplos - valores)

        if tipo == "DIARIO" and "1" not in valores:
            faltando.append("dia 1")

        if faltando:
            erro(f"FORM_{tipo}_URL sem o valor de exemplo {', '.join(faltando)}")
        else:
            ok(f"FORM_{tipo}_URL com os valores de exemplo")

    if not config.FORMS_WEBHOOK_TOKEN:
        erro("FORMS_WEBHOOK_TOKEN vazio: o Apps Script não consegue avisar o servidor")
    elif len(config.FORMS_WEBHOOK_TOKEN) < 20 or config.FORMS_WEBHOOK_TOKEN.startswith("teste"):
        erro("FORMS_WEBHOOK_TOKEN curto ou de teste: gere um novo (ver docs/DEPLOY_VM.md, B5)")
    else:
        ok("FORMS_WEBHOOK_TOKEN configurado")


def conferir_servidor():

    secao("Servidor")

    deslocamento = datetime.now().astimezone().utcoffset()

    if deslocamento == timedelta(hours=-3):
        ok("fuso horário UTC-3 (São Paulo)")
    else:
        erro(f"fuso horário UTC{deslocamento}: rode sudo timedatectl set-timezone America/Sao_Paulo")

    livre = shutil.disk_usage(config.RAIZ_PROJETO).free / 1024 ** 3

    if livre >= 3:
        ok(f"{livre:.1f} GB livres no disco")
    else:
        aviso(f"só {livre:.1f} GB livres no disco (as fotos ficam em saida/)")

    if config.REMBG_DEBUG:
        aviso("REMBG_DEBUG=true: grava cópias das fotos em debug_rembg/")
    else:
        ok(f"remoção de fundo: {config.REMBG_MODEL}, debug desligado")


def conferir_banco():

    secao("Banco de dados")

    try:

        from sqlalchemy import func, text

        from app.database import SessionLocal, engine
        from app.models import Convite, Grupo, Usuario

        with engine.connect() as conexao:
            conexao.execute(text("SELECT 1"))

    except Exception as falha:
        erro(f"não conectou: {type(falha).__name__}")
        return

    ok("conexão OK")

    db = SessionLocal()

    try:

        try:
            grupos = db.query(Grupo).order_by(Grupo.id).all()
        except Exception:
            erro("tabelas desatualizadas: rode python create_tables.py")
            return

        if not any(g.id == 0 for g in grupos):
            erro("grupo 0 não existe: rode python create_tables.py")

        sem_grupo = db.query(func.count(Usuario.id)).filter(Usuario.grupo_id.is_(None)).scalar()

        if sem_grupo:
            aviso(f"{sem_grupo} conta(s) sem grupo: rode python create_tables.py")

        hoje = date.today()

        participantes = [g for g in grupos if g.id != 0]

        if not participantes:
            aviso("nenhum grupo de participantes: python grupos.py definir 1 --inicio ... --fim ...")

        for grupo in participantes:

            convites = db.query(func.count(Convite.id)).filter(Convite.grupo_id == grupo.id).scalar()
            contas = db.query(func.count(Usuario.id)).filter(Usuario.grupo_id == grupo.id).scalar()

            if not (grupo.inicio and grupo.fim):
                aviso(f"grupo {grupo.id} sem datas")
                continue

            situacao = (
                "encerrado" if hoje > grupo.fim
                else "em andamento" if hoje >= grupo.inicio
                else "não começou"
            )

            texto = (
                f"grupo {grupo.id}: {grupo.inicio:%d/%m} a {grupo.fim:%d/%m} ({situacao}), "
                f"{convites} convite(s), {contas} conta(s)"
            )

            if situacao != "encerrado" and not convites:
                aviso(texto + " → importe os convites")
            else:
                ok(texto)

    finally:
        db.close()


def conferir_https(url):

    secao(f"HTTPS ({url})")

    try:

        with urllib.request.urlopen(url.rstrip("/") + "/saude", timeout=15) as resposta:
            dados = json.loads(resposta.read().decode() or "{}")

        if dados.get("ok"):
            ok("GET /saude respondeu: servidor e banco OK, certificado válido")
        else:
            erro(f"GET /saude respondeu, mas com problema: {dados}")

    except urllib.error.HTTPError as falha:
        erro(f"GET /saude respondeu {falha.code} (o banco está acessível?)")

    except Exception as falha:
        erro(f"não acessou {url}: {type(falha).__name__} (Caddy, DuckDNS ou firewall)")


def conferir_modelos():

    secao("Chamada aos modelos do Gemini (2 requisições)")

    from google import genai

    cliente = genai.Client(api_key=config.GEMINI_API_KEY)

    for modelo in (config.GEMINI_MODEL_ANALISE, config.GEMINI_MODEL_RECOMENDACAO):

        try:
            cliente.models.generate_content(model=modelo, contents="Responda apenas OK")
            ok(f"{modelo} respondeu")
        except Exception as falha:
            erro(f"{modelo}: {type(falha).__name__}: {str(falha)[:120]}")


def main():

    parser = argparse.ArgumentParser(description="Confere o ambiente do PLUM")
    parser.add_argument("--url", help="endereço público para testar o HTTPS (ex.: https://plum-tcc.duckdns.org)")
    parser.add_argument("--gemini", action="store_true", help="faz 1 chamada a cada modelo do Gemini")
    args = parser.parse_args()

    conferir_env()
    conferir_url()
    conferir_gemini()
    conferir_teste()
    conferir_servidor()
    conferir_banco()

    if args.url:
        conferir_https(args.url)

    if args.gemini:
        conferir_modelos()

    print(f"\nResultado: {resultado['erro']} erro(s), {resultado['aviso']} aviso(s)")

    sys.exit(1 if resultado["erro"] else 0)


if __name__ == "__main__":
    main()
