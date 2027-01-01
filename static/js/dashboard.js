/* Dashboard: carrega vendas do dia via API relativa, com estados de carga/erro/vazio
 * e um único temporizador de atualização (configurável; 0 desativa o polling). */
(function () {
  "use strict";

  var dadosEl = document.getElementById("dashboard-dados");
  if (!dadosEl) {
    return;
  }

  var dadosIniciais = JSON.parse(dadosEl.textContent);
  var dataAtual = dadosIniciais.data;
  var pollingSegundos = Number(dadosIniciais.polling_segundos || 0);
  var temporizador = null;
  var graficoVendedor = null;
  var graficoFilial = null;

  function formatarMoeda(valorTexto) {
    var numero = Number(valorTexto);
    if (!isFinite(numero)) {
      return "R$ 0,00";
    }
    return numero.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }

  function mostrarErro(mensagem) {
    var alerta = document.getElementById("alerta-erro");
    if (!alerta) {
      return;
    }
    if (mensagem) {
      alerta.textContent = mensagem;
      alerta.classList.remove("d-none");
    } else {
      alerta.textContent = "";
      alerta.classList.add("d-none");
    }
  }

  function mostrarEstado(nome, estado) {
    var mapa = {
      vendedor: {
        carregando: document.getElementById("estado-carregando-vendedor"),
        vazio: document.getElementById("estado-vazio-vendedor")
      },
      filial: {
        carregando: document.getElementById("estado-carregando-filial"),
        vazio: document.getElementById("estado-vazio-filial")
      }
    };
    var elementos = mapa[nome];
    if (!elementos) {
      return;
    }
    if (elementos.carregando) {
      elementos.carregando.classList.toggle("d-none", estado !== "carregando");
    }
    if (elementos.vazio) {
      elementos.vazio.classList.toggle("d-none", estado !== "vazio");
    }
  }

  function obterGrafico(nome) {
    var id = nome === "vendedor" ? "grafico-vendedor" : "grafico-filial";
    var elemento = document.getElementById(id);
    if (!elemento || !window.echarts) {
      return null;
    }
    var existente = window.echarts.getInstanceByDom(elemento);
    if (existente) {
      return existente;
    }
    return window.echarts.init(elemento);
  }

  function desenharGrafico(nome, itens, chaveCodigo, chaveNome, cor) {
    var grafico = obterGrafico(nome);
    if (!grafico) {
      return;
    }
    var rotulos = itens.map(function (item) {
      return item[chaveNome] + " (" + item[chaveCodigo] + ")";
    });
    var valores = itens.map(function (item) {
      return Number(item.valor);
    });
    grafico.setOption(
      {
        tooltip: {
          trigger: "axis",
          valueFormatter: function (valor) {
            return formatarMoeda(valor);
          }
        },
        grid: { left: 60, right: 20, top: 20, bottom: 60, containLabel: true },
        xAxis: {
          type: "category",
          data: rotulos,
          axisLabel: { interval: 0, rotate: rotulos.length > 4 ? 25 : 0 }
        },
        yAxis: {
          type: "value",
          axisLabel: {
            formatter: function (valor) {
              return formatarMoeda(valor);
            }
          }
        },
        series: [
          {
            name: nome === "vendedor" ? "Vendas por vendedor" : "Vendas por filial",
            type: "bar",
            data: valores,
            itemStyle: { color: cor, borderRadius: [4, 4, 0, 0] },
            barMaxWidth: 48
          }
        ]
      },
      true
    );
    if (itens.length === 0) {
      grafico.clear();
    }
    grafico.resize();
  }

  function preencherTabela(idTbody, itens, chaveCodigo, chaveNome) {
    var tabela = document.getElementById(idTbody);
    if (!tabela) {
      return;
    }
    var tbody = tabela.querySelector("tbody");
    if (!tbody) {
      return;
    }
    while (tbody.firstChild) {
      tbody.removeChild(tbody.firstChild);
    }
    if (itens.length === 0) {
      var linhaVazia = document.createElement("tr");
      var celulaVazia = document.createElement("td");
      celulaVazia.colSpan = 2;
      celulaVazia.className = "text-muted";
      celulaVazia.textContent = "Sem dados.";
      linhaVazia.appendChild(celulaVazia);
      tbody.appendChild(linhaVazia);
      return;
    }
    itens.forEach(function (item) {
      var linha = document.createElement("tr");
      var nome = document.createElement("td");
      nome.textContent = item[chaveNome] + " (" + item[chaveCodigo] + ")";
      var valor = document.createElement("td");
      valor.className = "text-end";
      valor.textContent = formatarMoeda(item.valor);
      linha.appendChild(nome);
      linha.appendChild(valor);
      tbody.appendChild(linha);
    });
  }

  function buscarJson(url) {
    return fetch(url, {
      method: "GET",
      credentials: "same-origin",
      headers: { Accept: "application/json" }
    }).then(function (resposta) {
      if (!resposta.ok) {
        return resposta
          .json()
          .catch(function () {
            return {};
          })
          .then(function (corpo) {
            throw new Error(corpo.erro || "Falha ao consultar a API (" + resposta.status + ").");
          });
      }
      return resposta.json();
    });
  }

  function aplicarVendedor(resumo) {
    var total = document.getElementById("total-vendedor");
    if (total) {
      total.textContent = formatarMoeda(resumo.total);
    }
    preencherTabela("tabela-vendedor", resumo.itens || [], "vendedor_codigo", "vendedor_nome");
    desenharGrafico("vendedor", resumo.itens || [], "vendedor_codigo", "vendedor_nome", "#1b7f79");
    mostrarEstado("vendedor", (resumo.itens || []).length ? "ok" : "vazio");
  }

  function aplicarFilial(resumo) {
    var total = document.getElementById("total-filial");
    var observacao = document.getElementById("observacao-filial");
    if (total) {
      total.textContent = formatarMoeda(resumo.total);
    }
    if (observacao) {
      observacao.textContent = resumo.fonte_configurada
        ? "Somatório por filial"
        : "Fonte de vendas por filial não configurada";
    }
    preencherTabela("tabela-filial", resumo.itens || [], "filial_codigo", "filial_nome");
    desenharGrafico("filial", resumo.itens || [], "filial_codigo", "filial_nome", "#0d3b66");
    var estado = "ok";
    if (!resumo.fonte_configurada || (resumo.itens || []).length === 0) {
      estado = "vazio";
      var vazio = document.getElementById("estado-vazio-filial");
      if (vazio) {
        vazio.textContent = resumo.fonte_configurada
          ? "Nenhuma venda registrada para esta data."
          : "Fonte de vendas por filial não configurada neste ambiente.";
      }
    }
    mostrarEstado("filial", estado);
  }

  function aplicarUltimoPedido(corpo, ok) {
    var valor = document.getElementById("ultimo-pedido-valor");
    var status = document.getElementById("ultimo-pedido-status");
    if (!valor || !status) {
      return;
    }
    if (ok && corpo && corpo.disponivel) {
      valor.textContent = corpo.texto || corpo.hora || "—";
      status.textContent = "disponível";
      status.className = "badge text-bg-success";
    } else {
      valor.textContent = "Último pedido indisponível";
      status.textContent = "indisponível";
      status.className = "badge text-bg-warning";
    }
  }

  function carregarUltimoPedido() {
    buscarJson("/api/v1/ultimo-pedido")
      .then(function (corpo) {
        aplicarUltimoPedido(corpo, true);
      })
      .catch(function () {
        aplicarUltimoPedido(null, false);
      });
  }

  function agendar() {
    if (temporizador) {
      window.clearTimeout(temporizador);
      temporizador = null;
    }
    if (pollingSegundos > 0) {
      temporizador = window.setTimeout(function () {
        if (document.hidden) {
          agendar();
          return;
        }
        carregarDados(false);
      }, pollingSegundos * 1000);
    }
  }

  function carregarDados(mostrarCarregando) {
    mostrarErro("");
    if (mostrarCarregando) {
      mostrarEstado("vendedor", "carregando");
      mostrarEstado("filial", "carregando");
    }
    var consulta = "?data=" + encodeURIComponent(dataAtual);
    var promessas = [
      buscarJson("/api/v1/vendas/dia-por-vendedor" + consulta),
      buscarJson("/api/v1/vendas/dia-por-filial" + consulta),
      buscarJson("/api/v1/ultimo-pedido")
        .then(function (corpo) {
          aplicarUltimoPedido(corpo, true);
        })
        .catch(function () {
          aplicarUltimoPedido(null, false);
        })
    ];
    Promise.all(promessas)
      .then(function (respostas) {
        aplicarVendedor(respostas[0]);
        aplicarFilial(respostas[1]);
      })
      .catch(function (erro) {
        mostrarErro(
          "Não foi possível atualizar os dados do dia: " + erro.message + " Tente novamente."
        );
        mostrarEstado("vendedor", "ok");
        mostrarEstado("filial", "ok");
      })
      .then(agendar);
  }

  var botaoAtualizar = document.getElementById("btn-atualizar");
  if (botaoAtualizar) {
    botaoAtualizar.addEventListener("click", function () {
      carregarDados(true);
    });
  }

  window.addEventListener("resize", function () {
    if (graficoVendedor) {
      graficoVendedor.resize();
    }
    if (graficoFilial) {
      graficoFilial.resize();
    }
  });

  // Primeira renderização: usa os dados já calculados no servidor e atualiza via API.
  graficoVendedor = obterGrafico("vendedor");
  graficoFilial = obterGrafico("filial");
  if (dadosIniciais.vendedor) {
    aplicarVendedor(dadosIniciais.vendedor);
  }
  if (dadosIniciais.filial) {
    aplicarFilial(dadosIniciais.filial);
  }
  carregarDados(false);
})();
