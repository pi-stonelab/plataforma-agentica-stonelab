"""Base dos conectores de escritório (Google Workspace e Microsoft 365): agenda, planilhas, documentos e arquivos
da conta de CADA pessoa, com OAuth2 (ver `oauth.py` e `credenciais.py`).

As duas integrações respondem as mesmas operações, no mesmo formato, e as ferramentas de `documentos_e_agenda/`
não sabem de qual vêm. Cada operação recebe o `id_usuario` e usa só a conta dele:

- `eventos(id_usuario, data_inicio, data_fim, limite)` -> (lista, truncado). Evento: titulo, inicio, fim ("AAAA-MM-DD"
  de dia inteiro ou "AAAA-MM-DDTHH:MM", horário de Brasília), dia_inteiro, local, convidados (quantos).
- `criar_evento(id_usuario, evento)` -> titulo, inicio, fim. `evento` traz titulo, inicio e fim (datetime sem fuso, de
  Brasília), local, descricao, convidados (e-mails já conferidos) e id_unico (para não duplicar se o pedido repetir).
- `arquivos(id_usuario, consulta, tipo, limite)` -> lista de id_arquivo, titulo, tipo (planilha, documento, pasta,
  outro) e modificado_em.
- `descrever_planilha(id_usuario, id_arquivo)` -> titulo e abas (cada uma com o titulo).
- `ler_planilha(id_usuario, id_arquivo, aba, intervalo, limite)` -> titulo, aba, intervalo, linhas (listas de texto)
  e truncado.
- `adicionar_linha(id_usuario, id_arquivo, aba, valores)` -> linhas_adicionadas.
- `criar_planilha(id_usuario, titulo, linhas)` -> id_arquivo, titulo, link.
- `documento(id_usuario, id_arquivo, limite)` -> titulo, texto (até `limite` caracteres) e truncado.
- `mensagens_pessoais(id_usuario, consulta, limite)` -> (lista de resumos, truncado), da caixa de entrada da pessoa.
  `consulta`: data_inicio, data_fim e, se houver, remetente e assunto. Resumo: `resumo_de_mensagem.resumir`. Só o
  Google lê a caixa (Gmail); o Microsoft 365 responde que ainda não.

Modos (`<SERVICO>_MODO`): `real` fala com a API da pessoa; `simulado` responde do `escritorio_simulado` (sem rede e
sem conta); `desligado`. No modo real, sem conta ligada ou sem a permissão pedida a ferramenta responde
`integracao_indisponivel` ("conta não ligada") e a pessoa liga a conta em Conectores.

O que não muda de uma API para a outra, e vive aqui: o pedido com o token da pessoa (e, num 401, uma única renovação
e repetição), a tradução das recusas (limite de pedidos, falta de permissão, sem acesso ao item, conta desligada), o
domínio permitido para convidados e o `testar`.
"""

import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from ferramentas import dados_sinteticos
from ferramentas.base import EfeitoIncerto, ErroFerramenta
from ferramentas.integracoes import credenciais
from ferramentas.integracoes.cliente_http import RespostaInvalida
from ferramentas.integracoes.conector import DestinoNaoPermitido, TravasPorChave, ler_lista
from ferramentas.integracoes.conta_da_pessoa import ConectorComContaDaPessoa
from ferramentas.integracoes.escritorio_simulado import MundoSimulado
from ferramentas.integracoes.formatos import PADRAO_NUMERO

FUSO = ZoneInfo("America/Sao_Paulo")
PADRAO_ID_ARQUIVO = re.compile(r"[A-Za-z0-9!_-]{5,128}")
PADRAO_DOMINIO = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?){1,4}")
PADRAO_INTERVALO = re.compile(r"([A-Za-z]{1,3})([1-9][0-9]{0,5}):([A-Za-z]{1,3})([1-9][0-9]{0,5})")
# Texto de remetente ou assunto que vai dentro de aspas numa busca de e-mail: letras, números, espaço e `. @ + ' -`.
# Sem aspas, barra, dois-pontos nem parênteses, o texto do modelo nunca vira operador da busca.
PADRAO_TERMO_DA_BUSCA = re.compile(r"[\w .@+'-]{1,120}")
METODOS_DE_LEITURA = ("GET", "HEAD")
TIPOS_DE_ARQUIVO = ("planilha", "documento", "qualquer")
DOMINIOS_SIMULADOS = ("stonesim.example",)  # o domínio do diretório do mock (DOC-MOCK §3.3)
MENSAGEM_ENVIO_SIMULADO = (
    "O {rotulo} está em modo de demonstração e não envia e-mail. Escolha outra forma de envio em Conectores."
)
MENSAGEM_NAO_ENCONTRADO = "Arquivo não encontrado, ou a sua conta não tem acesso a ele."
MENSAGEM_ABA_NAO_ENCONTRADA = "Aba não encontrada nesta planilha. As abas que existem vêm em dados."  # títulos são texto de terceiros


def limitar_intervalo(intervalo, limite):
    """"A1:F500" com `limite` linhas -> "A1:F{primeira + limite}" (uma linha a mais que o limite, para saber se truncou)."""
    achado = PADRAO_INTERVALO.fullmatch(intervalo)
    coluna_a, linha_a, coluna_b, linha_b = achado.groups()
    return f"{coluna_a.upper()}{linha_a}:{coluna_b.upper()}{min(int(linha_b), int(linha_a) + limite)}"


def valor_da_celula(texto):
    """O que vai à API ao gravar uma célula: número com cara de número (para somar na planilha) ou o texto como está."""
    if PADRAO_NUMERO.fullmatch(texto):
        numero = float(texto)
        return int(numero) if "." not in texto else numero
    return texto


def texto_da_celula(valor):
    """O valor de uma célula como texto (a API devolve número, texto ou vazio)."""
    return "" if valor is None else str(valor)


class ConectorDeEscritorio(ConectorComContaDaPessoa):
    modo_padrao = "desligado"
    servicos = ("autorizacao", "agenda", "planilhas", "documentos", "arquivos", "email")
    escopos_de_leitura = frozenset()  # a subclasse diz (o mínimo para ler agenda e arquivos)
    escopos_de_escrita = frozenset()  # a subclasse diz (só para as ferramentas de escrita)
    escopo_de_envio = ""  # a subclasse diz (só enviar e-mail: Gmail `gmail.send`, Outlook `Mail.Send`)
    fonte_real = ""
    fonte_simulada = ""

    def __init__(self):
        super().__init__()
        self.mundo = MundoSimulado()
        self._travas_de_escrita = TravasPorChave()  # escritas da mesma pessoa no mesmo arquivo andam uma de cada vez

    # --- relógio, fonte e domínios ------------------------------------------------------------------------------

    def agora_real(self):
        """O relógio de verdade (Brasília). A suíte de testes pode trocar este método."""
        return datetime.now(FUSO)

    def hoje(self, ambiente=os.environ):
        """O "hoje" das datas padrão: o real numa conta de verdade; o do mock no escritório simulado."""
        if self.modo(ambiente) == "real":
            return self.agora_real().date()
        return dados_sinteticos.HOJE_DO_MOCK

    def fonte(self, ambiente=os.environ):
        return self.fonte_simulada if self.demonstracao(ambiente) else self.fonte_real

    def dominios_permitidos(self, ambiente=os.environ):
        """Domínios dos e-mails que podem receber convite. Do .env (`ESCRITORIO_DOMINIOS`); no simulado, o do mock."""
        dominios = ler_lista(ambiente, "ESCRITORIO_DOMINIOS", PADRAO_DOMINIO)
        if not dominios and self.modo(ambiente) == "simulado":
            return list(DOMINIOS_SIMULADOS)
        return dominios

    def autorizar(self, id_usuario, com_escrita=False, ambiente=os.environ):
        """O endereço para ligar a conta com todas as permissões de agenda e arquivos (só leitura, a não ser que
        `com_escrita`). Em Conectores, cada serviço pede só os escopos dele (`contas.autorizar`)."""
        escopos = self.escopos_de_leitura | (self.escopos_de_escrita if com_escrita else frozenset())
        return self.autorizar_escopos(id_usuario, escopos, ambiente=ambiente)

    def conta_ligada(self, id_usuario, ambiente=os.environ):
        """True se a pessoa pode usar agenda ou arquivos agora: no simulado sempre; no real, se algum dos escopos de
        leitura vale na conta dela (quem só conectou o envio de e-mail não tem agenda nem arquivos)."""
        if self.modo(ambiente) == "simulado":
            return True
        credencial = credenciais.provedor().ler(id_usuario, self.nome)
        return credencial is not None and any(
            credencial.cobre({escopo}, self.mais_amplos) for escopo in self.escopos_de_leitura
        )

    def exigir_convidado(self, endereco, ambiente=os.environ):
        """O e-mail em minúsculas se o domínio dele está na lista permitida; senão `DestinoNaoPermitido`."""
        endereco = endereco.strip().lower()
        _, arroba, dominio = endereco.rpartition("@")
        if not arroba:
            raise DestinoNaoPermitido("destino fora da lista permitida")
        self.exigir_destino(dominio, self.dominios_permitidos(ambiente))
        return endereco

    def _chamar_api(self, ambiente, id_usuario, servico, escopos, metodo, url, **pedido):
        """O pedido com o token da pessoa; devolve o JSON (objeto). 404 vira `nao_encontrado`.

        Resposta que não é um objeto: numa leitura, `RespostaInvalida`; numa escrita, `EfeitoIncerto` (o serviço aceitou
        o pedido, então a ação pode ter acontecido, e "nada foi feito" seria mentira)."""
        resposta = self._pedir_da_pessoa(ambiente, id_usuario, servico, escopos, metodo, url, **pedido)
        if resposta.status == 404:
            raise ErroFerramenta("nao_encontrado", MENSAGEM_NAO_ENCONTRADO)
        if not isinstance(resposta.dados, dict):
            raise self.resposta_fora_do_formato(metodo)
        return resposta.dados

    @staticmethod
    def resposta_fora_do_formato(metodo):
        """A exceção para uma resposta 2xx que não dá para usar: `RespostaInvalida` na leitura, `EfeitoIncerto` na escrita."""
        return RespostaInvalida("resposta fora do formato") if metodo.upper() in METODOS_DE_LEITURA else EfeitoIncerto()

    def _aba_existente(self, planilha, aba):
        """O nome da aba pedida (ou da primeira). Aba que não existe: `nao_encontrado` com a mensagem fixa e os títulos
        em `dados` (texto da planilha vem sob o invólucro de terceiros e passa pela máscara; nunca na mensagem)."""
        titulos = [a["titulo"] for a in planilha["abas"]]
        if aba is None:
            return titulos[0]
        if aba not in titulos:
            raise ErroFerramenta("nao_encontrado", MENSAGEM_ABA_NAO_ENCONTRADA, {"abas": titulos})
        return aba

    # --- as operações (o simulado ou a API de verdade) -----------------------------------------------------------

    def _operacao(self, nome, ambiente, id_usuario, *argumentos):
        if self._ligado(ambiente) == "simulado":
            return getattr(self.mundo, nome)(id_usuario, *argumentos)
        return getattr(self, f"{nome}_real")(ambiente, id_usuario, *argumentos)

    def eventos(self, id_usuario, data_inicio, data_fim, limite, ambiente=os.environ):
        return self._operacao("eventos", ambiente, id_usuario, data_inicio, data_fim, limite)

    def criar_evento(self, id_usuario, evento, ambiente=os.environ):
        for convidado in evento.get("convidados", ()):  # confere de novo na hora de criar: a lista do .env pode ter mudado
            self.exigir_convidado(convidado, ambiente)
        return self._operacao("criar_evento", ambiente, id_usuario, evento)

    def arquivos(self, id_usuario, consulta, tipo, limite, ambiente=os.environ):
        return self._operacao("arquivos", ambiente, id_usuario, consulta, tipo, limite)

    def descrever_planilha(self, id_usuario, id_arquivo, ambiente=os.environ):
        return self._operacao("descrever_planilha", ambiente, id_usuario, id_arquivo)

    def ler_planilha(self, id_usuario, id_arquivo, aba, intervalo, limite, ambiente=os.environ):
        return self._operacao("ler_planilha", ambiente, id_usuario, id_arquivo, aba, intervalo, limite)

    def adicionar_linha(self, id_usuario, id_arquivo, aba, valores, ambiente=os.environ):
        return self._operacao("adicionar_linha", ambiente, id_usuario, id_arquivo, aba, valores)

    def criar_planilha(self, id_usuario, titulo, linhas, ambiente=os.environ):
        return self._operacao("criar_planilha", ambiente, id_usuario, titulo, linhas)

    def documento(self, id_usuario, id_arquivo, limite, ambiente=os.environ):
        return self._operacao("documento", ambiente, id_usuario, id_arquivo, limite)

    def mensagens_pessoais(self, id_usuario, consulta, limite, ambiente=os.environ):
        return self._operacao("mensagens_pessoais", ambiente, id_usuario, consulta, limite)

    def enviar_email(self, id_usuario, mime, ambiente=os.environ):
        """Envia a mensagem pronta (RFC 822, em bytes) pela caixa da pessoa. Só no modo real: o escritório simulado
        não tem caixa de e-mail, e nada sai de verdade."""
        if self._ligado(ambiente) == "simulado":
            raise ErroFerramenta("integracao_indisponivel", MENSAGEM_ENVIO_SIMULADO.format(rotulo=self.rotulo))
        return self.enviar_email_real(ambiente, id_usuario, mime)

    # --- teste de quem configura ---------------------------------------------------------------------------------

    def testar(self, ambiente=os.environ):
        if self._ligado(ambiente) == "simulado":
            return "Modo simulado: agenda, planilhas e documentos de demonstração, sem conta e sem rede."
        return self.testar_app(ambiente)

    def reiniciar(self):
        super().reiniciar()
        self.mundo.limpar()


def horario_local(texto, fuso_do_texto=FUSO):
    """Data e hora de uma API ("2026-10-16T14:00:00-03:00", ou sem fuso, que vale `fuso_do_texto`) como horário de
    Brasília ("2026-10-16T14:00"). Formato estranho: `ValueError`."""
    momento = datetime.fromisoformat(texto)
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=fuso_do_texto)
    return momento.astimezone(FUSO).replace(tzinfo=None).isoformat(timespec="minutes")
