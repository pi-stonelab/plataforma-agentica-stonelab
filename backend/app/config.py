"""Configuração lida do .env (nunca escrever valores secretos aqui)."""

from typing import Literal

from agentes.agente_atendimento.agente import (
    MAX_PASSOS,
    PASSOS_MAXIMOS_POR_TURNO,
    SEGUNDOS_MAXIMOS_POR_TURNO,
)
from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Configuracao(BaseSettings):
    # Procura o .env na pasta atual e na raiz do repositório.
    # env_ignore_empty: linha vazia no .env (ex.: "LLM_MODELO=") vale como ausente e usa o padrão.
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), extra="ignore", env_ignore_empty=True
    )

    # Ex.: postgresql+psycopg://stonelab:<senha>@localhost:5432/stonelab
    database_url: str

    # Modelo (LLMClient). "mock" responde sem chamar o servidor (demo e testes).
    # LLM_URL e LLM_MODELO são os mesmos que o modo terminal do agente usa (agentes/terminal.py).
    llm_modo: Literal["ollama", "mock"] = "ollama"
    llm_url: str = ""
    llm_modelo: str = "qwen3.8:27b"
    # Teto de uma chamada. O motor passa o que sobra do turno em tempo_limite, que vence se for menor.
    llm_timeout_segundos: float = 300.0
    llm_tentativas: int = 3
    llm_max_simultaneas: int = 8
    turno_segundos: float | None = Field(default=None, gt=0, le=SEGUNDOS_MAXIMOS_POR_TURNO)

    # Login: segredo que assina o token (obrigatório para subir a API) e validade do token.
    jwt_segredo: SecretStr | None = None
    jwt_validade_horas: float = 8.0
    # Login por link (magic link). Endereço da interface que vai no e-mail, sem "#": o link é este endereço com
    # "#/login?token=..." no fim. Vem só daqui, nunca do cabeçalho Host do pedido (quem forjasse o Host receberia o
    # link de outra pessoa). O ?mock=0 faz o navegador de quem abre o link usar o back-end real.
    link_de_acesso_url: str = "http://127.0.0.1:8000/app/?mock=0"
    link_de_acesso_minutos: int = Field(default=15, ge=1, le=60)
    # Só em desenvolvimento e na demonstração: mostra no terminal do uvicorn o link dos endereços de exemplo (.example,
    # .test), como as contas da demo (@stonesim.example), que não recebem e-mail. Endereço real continua recebendo o link
    # por e-mail. Nunca ligar num servidor aberto: quem lê o terminal entra nessas contas.
    link_de_acesso_no_terminal: bool = False
    # E-mail do primeiro Gestor de acessos (conta G0001, criada pelo seed). Vazio: o endereço da demo
    # (gestao.acessos@stonesim.example). Com um e-mail real, o gestor recebe o link de acesso na caixa dele e autoriza
    # os outros e-mails na tela Acessos. Fica no .env, e não no código: o repositório é público.
    gestor_inicial_email: str = ""
    # Senha das contas da demo (python -m app.seed); --senha na linha de comando vence.
    seed_senha_demo: SecretStr | None = None

    # Chave Fernet das contas externas que cada pessoa liga em Conectores (tokens, senha do SMTP próprio, chat do
    # Telegram). Gerar: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())".
    # Sem ela as contas ficam só em memória e as rotas de conectar respondem 503. Perdê-la apaga as contas ligadas.
    chave_credenciais: SecretStr | None = None
    # Para onde o retorno do OAuth leva a pessoa (o front). Vazio: a mesma origem, "/".
    front_url: str = "/"

    # Automações: o agendador olha de tempos em tempos as que venceram. Desligado, as rotas funcionam e "rodar agora"
    # também, mas nada roda sozinho (os testes usam assim).
    automacoes_ligadas: bool = True
    automacoes_intervalo_segundos: float = Field(default=30.0, gt=0)
    # Passos por turno de uma automação (ninguém espera a resposta). Segue o limite do chat (MAX_PASSOS); o .env troca,
    # até o teto do motor. Era 15, porque 10 (KAN-38) parou uma rodada real com o Qwen.
    automacoes_max_passos: int = Field(default=MAX_PASSOS, ge=1, le=PASSOS_MAXIMOS_POR_TURNO)

    # Limite de gasto do mês por pessoa, no custo simulado (R$). É só aviso (80% e 100%): nada é bloqueado. 0 desliga o
    # limite do perfil. AdminGlobal, Auditor e GestorDeAcessos não têm limite.
    # Padrões estimados pelo grupo em 09/12: uso intenso do perfil x 1,5 (conta em docs/monitoramento-custo-dos-tokens.md).
    # [DECIDIR (Milene, frente 1): confirmar os valores e o que acontece em 100%.]
    limite_gasto_colaborador: float = Field(default=70.0, ge=0)
    limite_gasto_supervisor: float = Field(default=85.0, ge=0)

    # Cloudflare Access: SecretStr esconde o valor em prints e logs.
    cf_access_client_id: SecretStr | None = None
    cf_access_client_secret: SecretStr | None = None


configuracao = Configuracao()
