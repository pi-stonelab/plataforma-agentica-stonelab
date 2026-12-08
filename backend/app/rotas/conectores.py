"""Conectores: as contas externas que cada pessoa liga (Gmail, Agenda, Drive, Outlook, Slack, Jira, SMTP, Telegram).

A lista (`GET /conectores`) tem três seções: `suas_contas` (cada pessoa liga a dela), `plataforma` (integrações da
plataforma, só leitura) e `internos` (sistemas da Stone, só leitura). Regras de perfil:
- GestorDeAcessos não usa conectores: 403 em tudo;
- AdminGlobal e Auditor veem só `plataforma` e `internos` e nunca ligam conta (as outras rotas respondem 403);
- Colaborador e Supervisor ligam as próprias contas.

Segurança: o token, a senha do SMTP e o e-mail da conta nunca vão em URL, log, auditoria nem mensagem de erro. O
retorno do OAuth (`/conectores/retorno/{provedor}`) não tem Bearer, porque quem chama é o navegador vindo do serviço: a
pessoa vem do `state` (aleatório, de uso único, 10 minutos, ligado a ela e ao serviço). Sem `CHAVE_CREDENCIAIS` as
contas não têm onde ficar com segurança: as rotas de ligar respondem 503 (`app/credenciais_banco.py`).

Respostas: 404 conta que não existe; 409 a conta já está no estado pedido; 422 dado que não serve; 429 tentativas demais
de testar um SMTP; 502 o servidor SMTP não respondeu; 503 a plataforma ainda não liberou o serviço (falta a chave ou a
configuração do app).
"""

from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from fastapi.responses import RedirectResponse
from ferramentas import catalogo
from ferramentas.base import ErroFerramenta
from ferramentas.integracoes import cliente_http, contas, envio_de_email, oauth, registro
from ferramentas.integracoes.telegram.conector import CONECTOR as TELEGRAM
from pydantic import BaseModel, ConfigDict
from seguranca import permissoes as seg
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import credenciais_banco, models
from app.auth import AcessoAtual
from app.config import configuracao
from app.datas import iso
from app.db import obter_sessao
from app.registro import gravar_evento

smtp_proprio = contas.smtp_proprio  # a rota usa o SMTP próprio pela fachada de contas, sem importar o módulo do pacote

router = APIRouter(tags=["conectores"])

PROVEDORES_DE_RETORNO = ("google_workspace", "microsoft_365", "slack", "jira")
CAMPOS_DO_SMTP = {"host", "porta", "seguranca", "usuario", "senha", "remetente"}
MENSAGEM_PERFIL = "Seu perfil não liga contas externas."
MENSAGEM_CONTA = "Conta não encontrada."
MENSAGEM_DADOS_DO_SMTP = (
    "Dados do SMTP inválidos. Informe usuario e senha (e host, porta e seguranca, se o servidor não for reconhecido)."
)
MENSAGEM_NAO_LIBERADO = "Este serviço ainda não foi liberado pela administração da plataforma."
MENSAGEM_DEMONSTRACAO = "Este serviço está em modo de demonstração: não precisa conectar."
MENSAGEM_SERVICO_FORA = "O serviço não respondeu. Tente de novo em instantes."
MENSAGEM_JA_CONECTADA = "Esta conta já está conectada."
MENSAGEM_NAO_CONECTADA = "Esta conta não está conectada."
MENSAGEM_ROTA_NAO_PRONTA = "Essa forma de envio ainda não está pronta. Conecte a conta antes de escolhê-la."
MENSAGEM_JA_VINCULADO = "O Telegram já está vinculado. Desconecte antes de vincular outro chat."
AVISO_NAO_CONFERIDO = "O código de vínculo ainda não chegou ao bot. Abra o link no Telegram, toque em Iniciar e confira de novo."


class Preferencias(BaseModel):
    model_config = ConfigDict(extra="forbid")

    envio_de_email: Literal["plataforma", "smtp_proprio", "gmail", "outlook"]


# ---------------------------------------------------------------- apoio
def _id_da_pessoa(acesso) -> str:
    """O id da pessoa nas contas externas (o funcionário do diretório). Quem liga conta: Colaborador e Supervisor."""
    if isinstance(acesso.pessoa, (seg.AdminGlobal, seg.Auditor, seg.GestorDeAcessos)) or acesso.ferramentas is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=MENSAGEM_PERFIL)
    return acesso.ferramentas.id_usuario


def _exigir_armazenamento() -> None:
    if not credenciais_banco.ativo():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=credenciais_banco.MENSAGEM_SEM_CHAVE)


def _conta(nome: str) -> contas.Conta:
    conta = contas.buscar(nome)
    if conta is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_CONTA)
    return conta


def _auditar(id_usuario: str, acao: str, alvo: str, permitido: bool = True) -> None:
    gravar_evento(seg.Evento(quando=datetime.now(UTC), id_usuario=id_usuario, acao=acao, alvo=alvo, permitido=permitido))


def _ferramentas(nomes, fichas, usaveis=None) -> dict:
    """As ferramentas do cartão e quantas a pessoa pode usar agora. `usaveis`: as que a conta dela permite."""
    lista = [
        {
            "nome": nome,
            "descricao": fichas[nome]["descricao"],
            "liberada": fichas[nome]["liberada"] and (usaveis is None or nome in usaveis),
        }
        for nome in nomes
        if nome in fichas
    ]
    return {"ferramentas": lista, "ferramentas_liberadas": sum(item["liberada"] for item in lista)}


def _cartao(id_usuario: str, conta: contas.Conta, fichas: dict, armazenamento: bool) -> dict:
    situacao = contas.estado(id_usuario, conta)
    acoes = contas.acoes(id_usuario, conta) if armazenamento else []
    return {
        "nome": conta.nome,
        "rotulo": conta.rotulo,
        "descricao": conta.descricao,
        "estado": situacao,
        "conta": contas.conta_exibivel(id_usuario, conta),
        "desde": contas.desde(id_usuario, conta) if situacao == contas.CONECTADO else None,
        "acesso": contas.acesso(id_usuario, conta),
        "acessos_opcionais": contas.acessos_opcionais(id_usuario, conta),
        "saude": contas.saude(conta),
        "acoes": acoes,
        **_ferramentas(conta.ferramentas, fichas, contas.ferramentas_usaveis(id_usuario, conta)),
    }


def _linha_da_integracao(linha: dict, fichas: dict) -> dict:
    ligada = linha["modo"] != "desligado" and linha["configurado"]
    return {
        "nome": linha["nome"],
        "rotulo": linha["rotulo"],
        "estado": contas.CONECTADO if ligada else contas.NAO_CONFIGURADO,
        "modo": linha["modo"],
        "saude": linha["saude"],
        "servicos": linha["servicos"],
        **_ferramentas(linha["ferramentas"], fichas),
    }


def _envio_de_email(id_usuario: str) -> dict:
    return {
        "preferencia": envio_de_email.rota_da_pessoa(id_usuario),
        "opcoes": [
            {"valor": rota, "rotulo": envio_de_email.ROTULOS[rota], "pronta": envio_de_email.pronta(rota, id_usuario)}
            for rota in envio_de_email.ROTAS
        ],
    }


def _voltar(**parametros: str) -> RedirectResponse:
    """A volta para a tela de Conectores. Só o nome da conta ou um código de erro vão na URL: nunca token nem e-mail."""
    base = configuracao.front_url.rstrip("/")
    return RedirectResponse(f"{base}/#/conectores?{urlencode(parametros)}", status_code=status.HTTP_302_FOUND)


# ---------------------------------------------------------------- rotas
@router.get("/conectores")
def listar_conectores(acesso: AcessoAtual) -> dict:
    """Os conectores da pessoa, em três seções, mais a forma de envio de e-mail dela."""
    if isinstance(acesso.pessoa, seg.GestorDeAcessos):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=MENSAGEM_PERFIL)
    fichas = {ficha["nome"]: ficha for ficha in catalogo.listar_fichas(acesso.ferramentas)}
    armazenamento = credenciais_banco.ativo()
    nomes_das_contas = {conta.integracao for conta in contas.CONTAS.values() if conta.integracao}
    linhas = registro.estado_integracoes()
    resposta = {
        "armazenamento_ativo": armazenamento,
        "suas_contas": [],
        "plataforma": [
            _linha_da_integracao(linha, fichas)
            for linha in linhas
            if linha["tipo"] == "externo" and linha["nome"] not in nomes_das_contas
        ],
        "internos": [_linha_da_integracao(linha, fichas) for linha in linhas if linha["tipo"] == "interno"],
    }
    if acesso.ferramentas is not None and not isinstance(acesso.pessoa, (seg.AdminGlobal, seg.Auditor)):
        id_usuario = acesso.ferramentas.id_usuario
        resposta["suas_contas"] = [_cartao(id_usuario, conta, fichas, armazenamento) for conta in contas.CONTAS.values()]
        resposta["envio_de_email"] = _envio_de_email(id_usuario)
        resposta["provedores_smtp"] = smtp_proprio.provedores_exibiveis()
    return resposta


@router.get("/conectores/retorno/{provedor}", include_in_schema=False)
def retorno_da_autorizacao(
    provedor: str,
    sessao: Annotated[Session, Depends(obter_sessao)],
    code: Annotated[str | None, Query(max_length=2048)] = None,
    state: Annotated[str | None, Query(max_length=200)] = None,
    error: Annotated[str | None, Query(max_length=100)] = None,
) -> RedirectResponse:
    """Para onde o Google, a Microsoft, o Slack e a Atlassian devolvem a pessoa. Sem Bearer: a pessoa vem do `state`.

    Sempre termina numa volta (302) para a tela de Conectores, com `conectado=<conta>` ou `erro=<código>`."""
    if provedor not in PROVEDORES_DE_RETORNO:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_CONTA)
    if not credenciais_banco.ativo():
        return _voltar(erro="indisponivel")
    if error is not None:  # a pessoa recusou na tela do serviço: o pedido sai da fila e nada é guardado
        pedido = oauth.pedidos().retirar(state, provedor)
        if pedido is not None:
            _auditar(_conta_de_auditoria(sessao, pedido.id_usuario), "conectores.recusar", provedor, permitido=False)
        return _voltar(erro="recusado" if error == "access_denied" else "erro_do_provedor")

    def auditar_antes(id_funcionario: str, nome_da_conta: str) -> None:  # sem auditoria, o token não é guardado
        _auditar(_conta_de_auditoria(sessao, id_funcionario), "conectores.conectar", nome_da_conta)

    try:
        _, nome = contas.concluir_retorno(registro.conector(provedor), state, code, antes_de_guardar=auditar_antes)
    except oauth.AutorizacaoRecusada as erro:
        return _voltar(erro=erro.codigo)
    except cliente_http.CredencialRecusada:
        return _voltar(erro="configuracao")
    except (ConnectionError, TimeoutError):
        return _voltar(erro="servico_indisponivel")
    except ErroFerramenta:  # o serviço recusou um passo depois da troca do código (ex.: o site do Jira)
        return _voltar(erro="erro_do_provedor")
    return _voltar(conectado=nome)


def _conta_de_auditoria(sessao: Session, id_funcionario: str) -> str:
    """O id da conta da plataforma dona do funcionário (o que a auditoria usa); sem conta, o próprio id."""
    id_da_conta = sessao.scalar(select(models.Usuario.id).where(models.Usuario.id_funcionario == id_funcionario))
    return id_da_conta or id_funcionario


@router.get("/conectores/{nome}/autorizar")
def autorizar_conta(
    nome: str,
    acesso: AcessoAtual,
    escrita: Annotated[bool, Query()] = False,
    leitura_de_emails: Annotated[bool, Query()] = False,
    acessos: Annotated[str, Query(max_length=120, pattern=r"^[a-z_,]*$")] = "",
) -> dict:
    """O endereço da tela do serviço onde a pessoa autoriza. O front redireciona o navegador para ele.

    `escrita` soma o acesso de escrita do cartão; `leitura_de_emails`, o de ler a caixa de entrada (só o Gmail);
    `acessos`, as chaves (separadas por vírgula) dos acessos opcionais do cartão que ela escolheu (`acessos_opcionais`)."""
    id_usuario = _id_da_pessoa(acesso)
    conta = _conta(nome)
    if conta.forma != contas.OAUTH:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MENSAGEM_CONTA)
    escolhidos = [chave for chave in acessos.split(",") if chave]
    try:
        contas.escopos_para_autorizar(conta, escrita, leitura_de_emails, escolhidos)
    except ValueError as erro:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(erro)) from None
    _exigir_armazenamento()
    situacao = contas.estado(id_usuario, conta)
    if situacao == contas.NAO_CONFIGURADO:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=MENSAGEM_NAO_LIBERADO)
    if contas.modo_da_conta(conta) == "simulado":
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_DEMONSTRACAO)
    atual = contas.acesso(id_usuario, conta)
    ja_permitidos = {item["chave"] for item in contas.acessos_opcionais(id_usuario, conta) if item["permitido"]}
    if (
        situacao == contas.CONECTADO
        and (not escrita or atual["escrita"])
        and (not leitura_de_emails or atual["leitura"])
        and set(escolhidos) <= ja_permitidos
    ):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_JA_CONECTADA)
    _auditar(acesso.conta.id, "conectores.autorizar", conta.nome)  # antes da ação: falhou, nada acontece
    try:
        url = contas.autorizar(id_usuario, conta, escrita, leitura_de_emails, escolhidos)
    except ConnectionError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=MENSAGEM_NAO_LIBERADO) from None
    return {"url": url}


@router.delete("/conectores/{nome}")
def desconectar_conta(nome: str, acesso: AcessoAtual) -> dict:
    """Desconecta a conta (só os acessos deste cartão; sendo o último do provedor, revoga e esquece a conta toda)."""
    id_usuario = _id_da_pessoa(acesso)
    conta = _conta(nome)
    _exigir_armazenamento()
    if not contas.tem_algo_para_desconectar(id_usuario, conta):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_NAO_CONECTADA)
    _auditar(acesso.conta.id, "conectores.desconectar", conta.nome)  # antes da ação: falhou, nada acontece
    contas.desconectar(id_usuario, conta)
    return {"nome": conta.nome, "estado": contas.estado(id_usuario, conta)}


@router.post("/conectores/smtp")
def configurar_smtp(acesso: AcessoAtual, corpo: Annotated[dict, Body()]) -> dict:
    """Guarda o servidor SMTP da pessoa, depois de testar o login. A senha nunca volta: só o estado e a conta."""
    id_usuario = _id_da_pessoa(acesso)
    _exigir_armazenamento()
    try:
        remetente = smtp_proprio.salvar(
            id_usuario,
            _dados_do_smtp(corpo),
            antes_de_guardar=lambda: _auditar(acesso.conta.id, "conectores.configurar", smtp_proprio.NOME),
        )
    except smtp_proprio.RecusaDoSmtp as recusa:
        raise HTTPException(recusa.status, detail=recusa.mensagem) from None
    return {"nome": smtp_proprio.NOME, "estado": contas.CONECTADO, "conta": remetente}


def _dados_do_smtp(corpo: dict) -> smtp_proprio.DadosDoSmtp:
    """Confere o formato sem devolver o que foi digitado: o erro padrão do FastAPI ecoaria a senha na resposta.
    `host`, `porta` e `seguranca` vêm juntos ou não vêm: sem eles, o domínio do e-mail escolhe o servidor."""
    servidor = {campo: corpo.get(campo) for campo in ("host", "porta", "seguranca")}
    servidor_informado = any(valor is not None for valor in servidor.values())
    valido = (
        set(corpo) <= CAMPOS_DO_SMTP
        and all(isinstance(corpo.get(campo), str) for campo in ("usuario", "senha"))
        and isinstance(corpo.get("remetente", ""), str)
        and (
            not servidor_informado
            or (
                isinstance(servidor["host"], str)
                and isinstance(servidor["seguranca"], str)
                and isinstance(servidor["porta"], int)
                and not isinstance(servidor["porta"], bool)
            )
        )
    )
    if not valido:
        raise HTTPException(422, detail=MENSAGEM_DADOS_DO_SMTP)
    return smtp_proprio.dados_do_formulario(
        corpo["usuario"], corpo["senha"], remetente=corpo.get("remetente", ""), **servidor
    )


@router.put("/conectores/preferencias")
def definir_preferencias(acesso: AcessoAtual, corpo: Preferencias) -> dict:
    """Por onde o `enviar_email` envia para esta pessoa. A forma escolhida precisa estar pronta; ela nunca é trocada
    em silêncio depois (sem conta conectada, o envio recusa e diz o que fazer)."""
    id_usuario = _id_da_pessoa(acesso)
    _exigir_armazenamento()
    if not envio_de_email.pronta(corpo.envio_de_email, id_usuario):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_ROTA_NAO_PRONTA)
    _auditar(acesso.conta.id, "conectores.preferencia", corpo.envio_de_email)  # antes da ação: falhou, nada muda
    envio_de_email.provedor().guardar(id_usuario, corpo.envio_de_email)
    return _envio_de_email(id_usuario)


@router.post("/conectores/telegram/vincular")
def vincular_telegram(acesso: AcessoAtual) -> dict:
    """O link para a pessoa abrir no Telegram (vale 10 minutos). Depois, `conferir`."""
    id_usuario = _id_da_pessoa(acesso)
    _exigir_armazenamento()
    conta = contas.buscar("telegram")
    if contas.estado(id_usuario, conta) == contas.NAO_CONFIGURADO:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=MENSAGEM_NAO_LIBERADO)
    if contas.modo_da_conta(conta) == "simulado":
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_DEMONSTRACAO)
    if contas.conectada(id_usuario, conta):
        raise HTTPException(status.HTTP_409_CONFLICT, detail=MENSAGEM_JA_VINCULADO)
    _auditar(acesso.conta.id, "conectores.vincular", conta.nome)  # antes da ação: falhou, nenhum código é emitido
    try:
        vinculo = TELEGRAM.vincular(id_usuario)
    except ConnectionError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=MENSAGEM_NAO_LIBERADO) from None
    return {"link": vinculo.link, "expira_em": iso(vinculo.expira_em)}


@router.post("/conectores/telegram/conferir")
def conferir_telegram(acesso: AcessoAtual, sessao: Annotated[Session, Depends(obter_sessao)]) -> dict:
    """Procura o código de vínculo nas mensagens do bot. `vinculado` diz se o chat da pessoa já está ligado."""
    id_usuario = _id_da_pessoa(acesso)
    _exigir_armazenamento()
    conta = contas.buscar("telegram")
    if contas.estado(id_usuario, conta) == contas.NAO_CONFIGURADO:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=MENSAGEM_NAO_LIBERADO)

    def auditar_antes(id_funcionario: str) -> None:  # pode ser o vínculo de outra pessoa que estava na fila do bot
        _auditar(_conta_de_auditoria(sessao, id_funcionario), "conectores.conectar", conta.nome)

    try:
        vinculado = TELEGRAM.conferir(id_usuario, antes_de_guardar=auditar_antes)
    except ConnectionError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=MENSAGEM_SERVICO_FORA) from None
    return {
        "vinculado": vinculado,
        "conta": contas.conta_exibivel(id_usuario, conta),
        "aviso": None if vinculado else AVISO_NAO_CONFERIDO,
    }

