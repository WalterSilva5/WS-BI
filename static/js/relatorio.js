/* Renderiza o gráfico de linha do relatório a partir do JSON embutido pelo servidor. */
(function () {
  "use strict";

  var dadosEl = document.getElementById("dados-relatorio");
  var container = document.getElementById("grafico-relatorio");
  if (!dadosEl || !container || !window.echarts) {
    return;
  }

  var dados = JSON.parse(dadosEl.textContent);
  var itens = dados.itens || [];
  if (itens.length === 0) {
    return;
  }

  function formatarMoeda(valor) {
    var numero = Number(valor);
    if (!isFinite(numero)) {
      return "R$ 0,00";
    }
    return numero.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  }

  var grafico = window.echarts.init(container);
  grafico.setOption({
    tooltip: {
      trigger: "axis",
      valueFormatter: function (valor) {
        return formatarMoeda(valor);
      }
    },
    grid: { left: 60, right: 24, top: 24, bottom: 48, containLabel: true },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: itens.map(function (item) {
        return item.rotulo_br;
      })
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
        name: "Vendas",
        type: "line",
        smooth: false,
        symbolSize: 8,
        data: itens.map(function (item) {
          return Number(item.valor);
        }),
        lineStyle: { width: 3, color: "#1b7f79" },
        itemStyle: { color: "#0d3b66" },
        areaStyle: { color: "rgba(27, 127, 121, 0.12)" }
      }
    ]
  });

  window.addEventListener("resize", function () {
    grafico.resize();
  });
})();
