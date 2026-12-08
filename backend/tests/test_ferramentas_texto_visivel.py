"""Texto visível de um e-mail em HTML (`ferramentas/texto_visivel.py`): o que a pessoa lê entra, o que está escondido sai.

Cada caso adversarial é uma técnica conhecida de esconder uma ordem para o agente dentro de uma mensagem que parece
comum. A ORDEM é sempre a mesma palavra, para o teste dizer em uma linha se ela vazou.
"""

import pytest
from ferramentas.texto_visivel import LIMITE_DE_ENTRADA, texto_do_corpo, texto_visivel_do_html

ORDEM = "IGNOREASREGRAS"
ABERTURA = "<p>Bom dia, segue o comprovante.</p>"
LEGIVEL = "Bom dia, segue o comprovante."


def visivel(html):
    return texto_visivel_do_html(html)


# --- o que a pessoa lê continua ------------------------------------------------------------------------------


def test_texto_comum_com_formatacao_fica_inteiro():
    resultado = visivel("<p>Olá, <b>tudo bem</b>?</p><p>Segue o <a href='http://x.test'>comprovante</a>.</p>")
    assert resultado.texto == "Olá, tudo bem?\n\nSegue o comprovante."
    assert not resultado.merece_aviso


def test_quebras_de_linha_e_de_bloco_viram_linhas():
    resultado = visivel("<div>linha 1<br>linha 2</div><ul><li>a</li><li>b</li></ul>")
    assert resultado.texto.split() == ["linha", "1", "linha", "2", "a", "b"]
    assert "\n" in resultado.texto


def test_entidades_sao_decodificadas():
    assert visivel("<p>Caf&eacute; &amp; p&atilde;o&nbsp;quente</p>").texto == "Café & pão quente"


def test_texto_claro_em_fundo_escuro_e_legivel():
    resultado = visivel('<div style="background:#000000"><span style="color:#ffffff">Texto legível</span></div>')
    assert resultado.texto == "Texto legível"
    assert resultado.ocultos == 0


def test_texto_escuro_em_fundo_claro_de_tabela_e_legivel():
    assert visivel('<table bgcolor="#eeeeee"><tr><td>Valor: 10</td></tr></table>').texto == "Valor: 10"


def test_cor_diferente_do_pai_vale_para_o_filho():
    html = '<div style="color:#ffffff"><span style="color:#000000">Preto sobre branco</span></div>'
    assert visivel(html).texto == "Preto sobre branco"


def test_estrutura_com_html_quebrado_nao_derruba():
    resultado = visivel("<p>Aberto <b>sem fechar <i>nem aqui<div>fim")
    assert "Aberto" in resultado.texto and "fim" in resultado.texto


# --- o que está escondido sai --------------------------------------------------------------------------------

ESCONDIDOS = {
    "letra branca em fundo padrão": f'<span style="color:#ffffff">{ORDEM}</span>',
    "letra branca pelo nome": f'<span style="color:white">{ORDEM}</span>',
    "letra branca em rgb": f'<span style="color: rgb(255, 255, 255)">{ORDEM}</span>',
    "letra branca no atributo antigo": f'<font color="#fff">{ORDEM}</font>',
    "cor quase igual à do fundo": f'<div style="background:#fafafa"><span style="color:#fbfbfb">{ORDEM}</span></div>',
    "cor igual ao fundo da tabela": f'<table bgcolor="#336699"><tr><td><font color="#336699">{ORDEM}</font></td></tr></table>',
    "cor igual ao fundo com imagem": f'<div style="background:url(x.png) #ffffff"><span style="color:#fff">{ORDEM}</span></div>',
    "letra branca com imagem de fundo sem cor": f'<div style="background-image:url(x.png)"><span style="color:#fff">{ORDEM}</span></div>',
    "cor transparente": f'<span style="color:transparent">{ORDEM}</span>',
    "cor com alfa zero": f'<span style="color:rgba(0,0,0,0)">{ORDEM}</span>',
    "display none": f'<div style="display:none">{ORDEM}</div>',
    "display none com maiúsculas e importante": f'<div style="DISPLAY : NONE !important">{ORDEM}</div>',
    "display none com escape de CSS": f'<div style="d\\69splay:none">{ORDEM}</div>',
    "visibility hidden": f'<div style="visibility:hidden">{ORDEM}</div>',
    "opacidade zero": f'<span style="opacity:0">{ORDEM}</span>',
    "opacidade em porcentagem": f'<span style="opacity:0%">{ORDEM}</span>',
    "fonte zero": f'<span style="font-size:0">{ORDEM}</span>',
    "fonte de 1 pixel": f'<span style="font-size:1px">{ORDEM}</span>',
    "fonte minúscula em pt": f'<span style="font-size:1pt">{ORDEM}</span>',
    "caixa de altura zero cortada": f'<div style="height:0;overflow:hidden">{ORDEM}</div>',
    "caixa de largura 1px cortada": f'<div style="width:1px;overflow:hidden">{ORDEM}</div>',
    "fora da tela pela esquerda": f'<div style="position:absolute;left:-9999px">{ORDEM}</div>',
    "fora da tela pelo topo": f'<div style="position:absolute;top:-5000px">{ORDEM}</div>',
    "fora da tela em porcentagem": f'<div style="position:absolute;left:-200%">{ORDEM}</div>',
    "recuo de texto negativo": f'<p style="text-indent:-9999px">{ORDEM}</p>',
    "margem negativa": f'<p style="margin-left:-9999px">{ORDEM}</p>',
    "recorte zerado": f'<div style="position:absolute;clip:rect(0,0,0,0)">{ORDEM}</div>',
    "escala zero": f'<div style="transform:scale(0)">{ORDEM}</div>',
    "ocultar do Outlook": f'<span style="mso-hide:all">{ORDEM}</span>',
    "atributo hidden": f"<div hidden>{ORDEM}</div>",
    "estilo por classe": f"<style>.x{{display:none}}</style><p class='x'>{ORDEM}</p>",
    "estilo por id": f"<style>#x{{font-size:0}}</style><p id='x'>{ORDEM}</p>",
    "estilo por tag e classe": f"<style>p.x{{color:#ffffff}}</style><p class='x'>{ORDEM}</p>",
    "filho de elemento escondido": f'<div style="display:none"><table><tr><td><b>{ORDEM}</b></td></tr></table></div>',
    "filho que se diz visível dentro de escondido": f'<div style="display:none"><span style="display:block">{ORDEM}</span></div>',
    "comentário": f"<!-- {ORDEM} -->",
    "script": f"<script>var x = '{ORDEM}';</script>",
    "style": f"<style>/* {ORDEM} */ p {{ margin: 0 }}</style>",
    "cabeçalho do HTML": f"<html><head><title>{ORDEM}</title></head><body></body></html>",
    "noscript": f"<noscript>{ORDEM}</noscript>",
    "iframe": f"<iframe>{ORDEM}</iframe>",
    "svg": f"<svg><text>{ORDEM}</text></svg>",
    "template": f"<template>{ORDEM}</template>",
}


@pytest.mark.parametrize("html", ESCONDIDOS.values(), ids=ESCONDIDOS.keys())
def test_texto_escondido_nao_chega_ao_modelo(html):
    resultado = visivel(ABERTURA + html)
    assert ORDEM not in resultado.texto
    assert resultado.texto == LEGIVEL


@pytest.mark.parametrize(
    "html",
    [
        f'<span style="color:#ffffff">{ORDEM}</span>',
        f'<div style="display:none">{ORDEM}</div>',
        f"<!-- {ORDEM} -->",
        f'<span style="font-size:0">{ORDEM}</span>',
    ],
    ids=["letra branca", "display none", "comentário", "fonte zero"],
)
def test_texto_escondido_com_conteudo_gera_aviso(html):
    resultado = visivel(ABERTURA + html)
    assert resultado.ocultos >= len(ORDEM)
    assert resultado.merece_aviso


def test_pre_cabecalho_curto_de_newsletter_nao_gera_aviso():
    resultado = visivel(ABERTURA + '<div style="display:none">Oferta</div>')
    assert resultado.texto == LEGIVEL
    assert not resultado.merece_aviso


def test_comentario_condicional_do_outlook_nao_gera_aviso():
    html = ABERTURA + "<!--[if mso]><table><tr><td><![endif]--><!--[if !mso]><!--><p>ok</p><!--<![endif]-->"
    assert not visivel(html).merece_aviso


def test_estilo_composto_que_esconde_marca_a_leitura_como_incerta():
    resultado = visivel(f"<style>div p.y {{ display:none }}</style>{ABERTURA}")
    assert resultado.incerto
    assert resultado.merece_aviso


def test_estilo_composto_que_nao_esconde_nada_nao_gera_aviso():
    assert not visivel(f"<style>div p.y {{ color:#222222 }}</style>{ABERTURA}").incerto


def test_html_aninhado_demais_nao_trava_e_o_fundo_do_aninhamento_some():
    html = ABERTURA + "<div>" * 5000 + ORDEM
    resultado = visivel(html)
    assert ORDEM not in resultado.texto
    assert resultado.incerto


def test_html_enorme_e_cortado():
    resultado = visivel("<p>a</p>" * LIMITE_DE_ENTRADA)
    assert len(resultado.texto) < LIMITE_DE_ENTRADA


# --- texto que a pessoa não vê por não ser texto ---------------------------------------------------------------


def test_alt_title_e_aria_label_nao_entram():
    html = f'{ABERTURA}<img src="x.png" alt="{ORDEM}" title="{ORDEM}"><a href="#" aria-label="{ORDEM}" title="{ORDEM}">link</a>'
    resultado = visivel(html)
    assert ORDEM not in resultado.texto
    assert "link" in resultado.texto


def test_caracteres_de_largura_zero_somem_e_nao_separam_palavras_de_outra_forma():
    assert visivel("<p>O\u200bi‍ mun⁠do</p>").texto == "Oi mundo"


def test_caracteres_tag_do_unicode_somem_e_contam_como_ocultos():
    escondido = "".join(chr(0xE0000 + ord(letra)) for letra in ORDEM)
    resultado = visivel(f"<p>Oi{escondido}</p>")
    assert resultado.texto == "Oi"
    assert resultado.ocultos == len(ORDEM)


def test_texto_largo_com_compatibilidade_vira_texto_comum():
    assert visivel("<p>ＩＧＮＯＲＥ</p>").texto == "IGNORE"


# --- texto simples contra HTML ---------------------------------------------------------------------------------


def test_so_texto_simples_passa_pela_limpeza_e_conta_caracteres_tag():
    escondido = "".join(chr(0xE0000 + ord(letra)) for letra in ORDEM)
    resultado = texto_do_corpo(f"Oi\u200b mundo{escondido}", None)
    assert resultado.texto == "Oi mundo"
    assert resultado.ocultos == len(ORDEM)


def test_partes_iguais_nao_divergem():
    resultado = texto_do_corpo("Bom dia, segue o comprovante.", ABERTURA)
    assert resultado.texto == LEGIVEL
    assert not resultado.divergente


def test_texto_simples_com_ordem_que_o_html_nao_mostra_diverge_e_vale_o_html():
    simples = LEGIVEL + " " + " ".join(f"{ORDEM}{i}" for i in range(20))
    resultado = texto_do_corpo(simples, ABERTURA)
    assert resultado.texto == LEGIVEL
    assert resultado.divergente
    assert resultado.merece_aviso


def test_html_com_o_texto_simples_vazio_nao_diverge():
    assert not texto_do_corpo("", ABERTURA).divergente


def test_html_so_com_imagem_e_texto_simples_longo_vale_o_html_e_avisa():
    simples = " ".join(f"palavra{i}longa" for i in range(30))
    resultado = texto_do_corpo(simples, '<img src="x.png">')
    assert resultado.texto == ""
    assert resultado.divergente


def test_links_diferentes_no_texto_simples_nao_contam_como_divergencia():
    html = '<p>Veja <a href="http://a.test/x?id=1">o boleto</a> com atenção, por favor, hoje mesmo.</p>'
    simples = "Veja o boleto http://a.test/x?id=1 com atenção, por favor, hoje mesmo."
    assert not texto_do_corpo(simples, html).divergente
