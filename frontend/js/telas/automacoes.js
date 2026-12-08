// Automações: agentes que rodam sozinhos numa agenda, em nome da pessoa e com as permissões dela.
// Rotas: #/automacoes (lista), #/automacoes/nova (formulário; aceita ?sugestao=<id>), #/automacoes/<id> (detalhe) e #/automacoes/<id>/editar.
// Quem não usa ferramentas (Admin, Auditor e Gestor de acessos) não vê esta área.
import { telaListaDeAutomacoes } from "./automacoesLista.js";
import { telaFormularioDeAutomacao } from "./automacaoFormulario.js";
import { telaDetalheDeAutomacao } from "./automacaoDetalhe.js";

const PERFIS_SEM_AUTOMACAO = ["AdminGlobal", "Auditor", "GestorDeAcessos"];

export const usaAutomacoes = (usuario) => Boolean(usuario) && !PERFIS_SEM_AUTOMACAO.includes(usuario.perfil);

export function telaAutomacoes(contexto) {
  const [primeiro, segundo] = contexto.parametros;
  if (primeiro === "nova") return telaFormularioDeAutomacao(contexto);
  if (primeiro && segundo === "editar") return telaFormularioDeAutomacao({ ...contexto, automacaoId: primeiro });
  if (primeiro) return telaDetalheDeAutomacao({ ...contexto, automacaoId: primeiro });
  return telaListaDeAutomacoes(contexto);
}
