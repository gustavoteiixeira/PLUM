# PLUM

Sistema de recomendação de combinações de vestuário com extração de metadados visuais e interação em linguagem natural. TCC de Ciência da Computação (UNIP, 2026).

O usuário fotografa as peças. O fundo é removido automaticamente, e o Google Gemini identifica categoria, cores, estilo, formalidade, tecido, ocasiões e estações. Depois, no **Chat Plu**, a pessoa pede um look em linguagem natural, e o Gemini monta a combinação **apenas com peças do guarda-roupa dela**, levando em conta o histórico e os looks que ela aprovou (👍).

## Funcionalidades
- **Conta sem senha:** cadastro com confirmação de e-mail (código de 6 dígitos) e um **código PLU** (`PLU-XXXXXXXXXX`) para entrar e recuperar a conta. A recuperação também funciona pelo e-mail.
- **Cadastro de peças:** foto da frente e, se quiser, do verso; prévia do recorte (aprovar, girar ou refazer); análise pelo Gemini numa única requisição.
- **Guarda-roupa:** filtros por categoria, detalhes, frente/verso e exclusão.
- **Chat Plu:** looks validados no servidor (ids, vagas e peças repetidas), avaliação 👍/👎 e aba **Outfits** com os looks aprovados.
- **Personalização:** os últimos looks 👍 formam um **perfil de gosto** (estilos, cores, paletas, formalidade) enviado como contexto ao modelo (feedback explícito / aprendizado em contexto).
- **Teste com participantes:** convites por e-mail, grupos com datas, formulário inicial obrigatório, feedback diário com lembrete às 19h, formulário final e bloqueio da instalação no fim do grupo (`docs/PARTICIPANTES.md`).
- **Métricas para o TCC:** tempos, tokens, falhas, novas tentativas, modelo reserva, correções dos looks e aprovação por nível de personalização (`relatorio_metricas.py`), além de SUS, NPS e comparação antes × depois a partir dos formulários (`analisar_formularios.py`).

## Tecnologias
| Camada | Tecnologia |
|---|---|
| App | React Native + Expo (SDK 57), React Navigation, expo-secure-store, expo-notifications |
| Backend | Python 3.12, FastAPI, SQLAlchemy, Pydantic, Uvicorn |
| Banco | PostgreSQL (Neon, região São Paulo) |
| IA | Google Gemini via `google-genai`: `gemini-3.5-flash-lite` (análise) e `gemini-3.1-flash-lite` (recomendação), cada um reserva do outro |
| Imagem | rembg (modelo `u2net`) + pós-processamento próprio da máscara (`mascara_service.py`), Pillow |
| Hospedagem | VM do Google Compute Engine (São Paulo) com Caddy (HTTPS) e systemd |
| Formulários | Google Forms com links pré-preenchidos e Apps Script |

As imagens ficam em disco na própria VM (`saida/`). O banco guarda só o caminho, e a URL pública é montada com o `APP_URL`.

## Arquitetura
```text
App Android (Expo)
   │ HTTPS (Caddy)
   ▼
FastAPI ── routers ──► services ──► models (SQLAlchemy) ──► PostgreSQL (Neon)
              │            ├─ imagem_service / mascara_service (rembg, fila com limite)
              │            ├─ gemini_client (tentativas, modelo reserva, métricas)
              │            └─ participacao_service (grupos, etapas, bloqueio)
              └─ /formularios/resposta ◄── Apps Script (Google Forms)
```

## Estrutura
```text
.
├── app/
│   ├── core/        config, exceções, fila do rembg, limites por IP, vocabulário, URLs
│   ├── routers/     usuario, background (imagens), roupa, recomendacao, participacao
│   ├── schemas/     validação Pydantic
│   ├── services/    regras de negócio (Gemini, imagem, recomendação, métricas, participação...)
│   ├── database.py
│   ├── main.py
│   └── models.py
├── frontPlum/       app Expo (screens, components, context, services)
├── docs/            DEPLOY_VM.md, APK.md, ROTEIRO_TESTES.md, PARTICIPANTES.md, FORMULARIOS.md, MUDANCAS_DOCUMENTACAO.md,
│                    GUIA_ATUALIZACAO_TCC.md (ponto de entrada para atualizar o TCC), PLANO_RESULTADOS_PARTICIPANTES.md, VERSAO_2.md,
│                    TRABALHOS_FUTUROS.md
├── create_tables.py          cria as tabelas e aplica as migrações (rodar após cada atualização)
├── resetar_dados.py          apaga TODOS os dados e imagens (pede confirmação)
├── grupos.py / convidados.py / formularios.py / contas.py   administração do teste
├── relatorio_metricas.py     métricas do app (CSVs para o TCC)
├── analisar_formularios.py   SUS, NPS e antes × depois (CSVs do Google Forms)
├── comparar_modelos.py       compara os dois modelos do Gemini nas mesmas entradas
├── verificar_ambiente.py     confere .env, fuso, banco, grupos e HTTPS antes dos testes
└── teste_chave_direta.py     testa a chave e os dois modelos do Gemini
```

## Como rodar (desenvolvimento local)

### Backend
```bash
python -m venv venv
venv\Scripts\activate              # Windows  (Linux/macOS: source venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env             # preencha DATABASE_URL, GEMINI_API_KEY, SERVER_IP, e-mail...
python create_tables.py
python teste_chave_direta.py       # ✅ nos dois modelos
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```
- Na primeira execução, o rembg baixa o modelo (~170 MB).
- Documentação da API: `http://localhost:8000/docs`.
- Para criar contas novas, o e-mail precisa estar convidado: `python convidados.py adicionar seu@email.com --grupo 0`.

### App
```bash
cd frontPlum
npm install
copy .env.example .env             # EXPO_PUBLIC_SERVER_IP = IP do PC na rede
npx expo start -c
```
O lembrete das 19h **não funciona no Expo Go**: as notificações exigem um APK (development build ou o APK final).

## Configuração (`.env`)
O `.env.example` traz todas as variáveis comentadas. As principais:

| Variável | Para quê |
|---|---|
| `DATABASE_URL` | PostgreSQL |
| `APP_URL` | Endereço público com HTTPS (na VM). Localmente, use `SERVER_IP` + `APP_PORT` |
| `GEMINI_API_KEY`, `GEMINI_MODEL_ANALISE`, `GEMINI_MODEL_RECOMENDACAO` | Gemini |
| `GEMINI_TENTATIVAS`, `GEMINI_ESPERA_*`, `GEMINI_USAR_RESERVA` | Comportamento com limite atingido (429) e indisponibilidade |
| `REMBG_*`, `FILA_*`, `UPLOAD_MAX_MB` | Remoção de fundo e fila |
| `EMAIL_REMETENTE`, `EMAIL_SENHA_APP` | Gmail com senha de app (códigos de verificação) |
| `LIMITE_ERROS_IP`, `LIMITE_EMAILS_IP_HORA`, `CHAT_MAX_CARACTERES` | Proteções |
| `EXIGIR_CONVITE`, `EXIGIR_INSTALACAO`, `FORM_*_URL`, `FORMS_WEBHOOK_TOKEN` | Teste com participantes |

No app (`frontPlum/.env`): `EXPO_PUBLIC_API_URL` em produção, ou `EXPO_PUBLIC_SERVER_IP` + `EXPO_PUBLIC_PORT` localmente.

## Métricas
```bash
python relatorio_metricas.py                  # participantes (grupos ≠ 0)
python relatorio_metricas.py --grupo 1        # um grupo
python relatorio_metricas.py --todos          # inclui os desenvolvedores
python analisar_formularios.py --inicial inicial.csv --diario diario.csv --final final.csv
```
Os CSVs ficam em `relatorios/` e abrem direto no Excel em português: `;` como separador e vírgula decimal. Eles trazem o código PLU e o grupo, nunca nome nem e-mail.

## Hospedagem (CPU e memória)
O que mais consome recursos é a remoção de fundo. Medições num PC de 6 núcleos, uma foto por vez:

| Modelo | Tempo por foto | RAM no pico |
|---|---|---|
| u2netp | 0,33 s | 0,8 GB |
| silueta | 0,61 s | 0,8 GB |
| **u2net (adotado)** | 0,54 s | 1,1 GB |
| isnet-general-use | 1,21 s | 1,7 GB |
| birefnet-general-lite | 5,79 s | 11,3 GB |

Use **1 worker** no uvicorn (cada worker carrega o modelo na sua própria memória), `REMBG_MAX_CONCORRENCIA=1` e `REMBG_THREADS` igual ao número de vCPUs. O passo a passo da VM está em `docs/DEPLOY_VM.md`.

## Segurança e privacidade
- O código PLU fica no SecureStore do celular e vai nos cabeçalhos das requisições. A comunicação usa HTTPS.
- **Limites por IP:** contam códigos inexistentes e e-mails enviados. O IP real vem do Caddy, e o `X-Forwarded-For` do cliente é ignorado.
- **Código de e-mail:** só o hash fica no banco; a comparação é em tempo constante e as tentativas são contadas com trava no banco.
- **Cadastro:** a resposta é a mesma para quem já tem conta (não revela quem tem), e só e-mails convidados podem se cadastrar.
- **Exclusão da conta:** participantes pedem por e-mail durante o teste e os pesquisadores excluem com `contas.py`; apaga os dados e as fotos, e as métricas ficam sem identificação.
- **Gemini na camada gratuita:** o Google pode usar o conteúdo enviado. Os termos do app explicam isso e pedem para não enviar fotos de pessoas.

## Autores
Gustavo Teixeira de Lima, Northon Dias Conceição e Willyam Oliveira de Lima. Orientação: Prof.ª Stephany Oliveira.
