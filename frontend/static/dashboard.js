const PALETA = [
  "#7c3aed",
  "#ec4899",
  "#f59e0b",
  "#10b981",
  "#3b82f6",
  "#f97316",
  "#a855f7",
  "#14b8a6",
  "#e11d48",
  "#84cc16",
];

const COLOR_ESTATUS = {
  activo: "#10b981",
  en_riesgo: "#f59e0b",
  inactivo: "#e11d48",
};

// Diccionario solo visual (no modifica los valores almacenados en Astra DB ni en la API)
const ETIQUETAS_VISUALES = {
  // Tipos de interacción
  mensaje: "Mensaje",
  comentario: "Comentario",
  reaccion: "Reacción",
  respuesta_encuesta: "Respuesta de encuesta",
  rsvp_evento: "RSVP de evento",
  // Temas (barras y mapa de calor Canal × Tema)
  arte_comisiones: "Arte y comisiones",
  reglas_moderacion: "Reglas y moderación",
  eventos_convenciones: "Eventos y convenciones",
  videojuegos: "Videojuegos",
  memes_humor: "Memes y humor",
  fursuits: "Fursuits",
  seguridad_privacidad: "Seguridad y privacidad",
  musica: "Música",
  // Etiquetas multivaluadas
  arte: "Arte",
  aviso: "Aviso",
  evento: "Evento",
  humor: "Humor",
  juegos: "Juegos",
  reglas: "Reglas",
  // Estatus de usuarios
  activo: "Activo",
  en_riesgo: "En riesgo",
  inactivo: "Inactivo",
};

function formatearEtiqueta(valor) {
  if (!valor) return "";
  const clave = String(valor).trim();
  if (ETIQUETAS_VISUALES[clave]) return ETIQUETAS_VISUALES[clave];
  const limpio = clave.replace(/_/g, " ");
  return limpio.charAt(0).toUpperCase() + limpio.slice(1);
}

const navUsername = document.getElementById("nav-username");
const navRole = document.getElementById("nav-role");
const logoutBtn = document.getElementById("logout-btn");
const toastContainer = document.getElementById("toast-container");

const kpiTotalInter = document.getElementById("kpi-total-inter");
const kpiHuerfanas = document.getElementById("kpi-huerfanas");
const kpiSentimiento = document.getElementById("kpi-sentimiento");
const kpiPolaridad = document.getElementById("kpi-polaridad");
const kpiReacciones = document.getElementById("kpi-reacciones");
const kpiReaccionesProm = document.getElementById("kpi-reacciones-prom");
const kpiUsuariosMini = document.getElementById("kpi-usuarios-mini");
const kpiRiesgoMini = document.getElementById("kpi-riesgo-mini");

const kpiUTotal = document.getElementById("kpi-u-total");
const kpiUArtistas = document.getElementById("kpi-u-artistas");
const kpiURiesgo = document.getElementById("kpi-u-riesgo");
const kpiUActivos = document.getElementById("kpi-u-activos");
const kpiUConsentimiento = document.getElementById("kpi-u-consentimiento");
const kpiUSinConsent = document.getElementById("kpi-u-sin-consent");
const kpiUSentimiento = document.getElementById("kpi-u-sentimiento");
const kpiUEventos = document.getElementById("kpi-u-eventos");

const cardsDinamicas = [
  document.getElementById("card-total-inter"),
  document.getElementById("card-sentimiento"),
  document.getElementById("card-reacciones"),
];
const eventFeed = document.getElementById("event-feed");
const recentList = document.getElementById("recent-list");

// Controles de tabla de Interacciones
const fICanal = document.getElementById("f-i-canal");
const fITema = document.getElementById("f-i-tema");
const fIEtiqueta = document.getElementById("f-i-etiqueta");
const fIRegistrado = document.getElementById("f-i-registrado");
const fIDesde = document.getElementById("f-i-desde");
const fIHasta = document.getElementById("f-i-hasta");
const fIUsuario = document.getElementById("f-i-usuario");
const fILimpiar = document.getElementById("f-i-limpiar");
const interTbody = document.getElementById("inter-tbody");
const interTableCount = document.getElementById("inter-table-count");
const interPageInfo = document.getElementById("inter-page-info");
const interPrev = document.getElementById("inter-prev");
const interNext = document.getElementById("inter-next");

// Controles de tabla de Usuarios
const fUEstatus = document.getElementById("f-u-estatus");
const fUPlataforma = document.getElementById("f-u-plataforma");
const fUInteres = document.getElementById("f-u-interes");
const fUArtista = document.getElementById("f-u-artista");
const fUConsentimiento = document.getElementById("f-u-consentimiento");
const fULimpiar = document.getElementById("f-u-limpiar");
const usersTbody = document.getElementById("users-tbody");
const usersTableCount = document.getElementById("users-table-count");
const usersPageInfo = document.getElementById("users-page-info");
const usersPrev = document.getElementById("users-prev");
const usersNext = document.getElementById("users-next");

const PAGE_SIZE = 10;
let interOffset = 0;
let interTotal = 0;
let usersOffset = 0;
let usersTotal = 0;
let debounceUsuarioTimer = null;

const charts = {};
let mapaLeaflet = null;
let capaMarcadores = null;
let puntosMapaTodos = [];
let filtroMapaActual = "todos";
let ultimosBoundsMapa = null;
let socket = null;
let cerrandoSesion = false;
let fueReconexion = false;
let pingTimer = null;
let primerEvento = true;

// --- Configuración global de Chart.js para tema claro creador ---
if (typeof Chart !== "undefined") {
  Chart.defaults.color = "#27272a";
  Chart.defaults.borderColor = "rgba(24, 24, 27, 0.08)";
  Chart.defaults.font.family = '"Segoe UI", system-ui, -apple-system, sans-serif';
}

// --- Pestañas ---
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    const destino = btn.dataset.tab;
    document.querySelectorAll(".tab-btn").forEach((b) => {
      const activo = b === btn;
      b.classList.toggle("active", activo);
      b.setAttribute("aria-selected", String(activo));
    });
    document.querySelectorAll(".view-section").forEach((sec) => {
      sec.classList.toggle("active", sec.id === `tab-${destino}`);
    });
    if (destino === "historico" && mapaLeaflet) {
      setTimeout(() => {
        mapaLeaflet.invalidateSize();
        if (ultimosBoundsMapa && ultimosBoundsMapa.length > 0) {
          mapaLeaflet.fitBounds(ultimosBoundsMapa, { padding: [30, 30], maxZoom: 5 });
        }
      }, 80);
    }
  });
});

function actualizarEstadoWS() {
  // Estado visual opcional (si se omitió el indicador del topbar, no bloquea el WebSocket)
}

function destellarCards() {
  cardsDinamicas.forEach((card) => {
    card.classList.remove("flash");
    void card.offsetWidth;
    card.classList.add("flash");
  });
}

function mostrarToast(titulo, detalle, clase = "created") {
  if (!toastContainer) return;
  const toast = document.createElement("div");
  toast.className = `toast ${clase}`;

  const tTitle = document.createElement("div");
  tTitle.className = "toast-title";
  tTitle.textContent = titulo;

  const tDetail = document.createElement("div");
  tDetail.className = "toast-detail";
  tDetail.textContent = detalle;

  toast.append(tTitle, tDetail);
  toastContainer.appendChild(toast);

  setTimeout(() => {
    toast.remove();
  }, 4000);
}

function formatearFechaLocal(isoUtc) {
  if (!isoUtc) return "—";
  const fecha = new Date(isoUtc);
  if (Number.isNaN(fecha.getTime())) return isoUtc;
  return fecha.toLocaleString("es-MX", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
  });
}

function clasePorLog(log) {
  const nivel = (log.nivel || "INFO").toUpperCase();
  const ev = (log.evento || "").toUpperCase();
  if (nivel === "ERROR" || ev === "INTERACCION_ELIMINADA" || ev === "ACCESO_DENEGADO") return "deleted";
  if (ev === "INTERACCION_CREADA") return "created";
  if (ev === "INTERACCION_ACTUALIZADA" || ev === "LOGIN_OK") return "updated";
  return "system";
}

function crearElementoLog(log) {
  const nivel = (log.nivel || "INFO").toUpperCase();
  const li = document.createElement("li");
  li.className = `event-item ${clasePorLog(log)}`;

  const head = document.createElement("div");
  head.className = "event-head";

  const spanTitulo = document.createElement("span");
  const badge = document.createElement("span");
  badge.className = `log-badge ${nivel.toLowerCase()}`;
  badge.textContent = nivel;

  const metodoTxt = log.metodo ? ` · ${log.metodo}` : "";
  const codigoTxt = log.codigo_http ? ` (${log.codigo_http})` : "";
  spanTitulo.append(badge, document.createTextNode(`${log.evento}${metodoTxt}${codigoTxt}`));

  const spanHora = document.createElement("span");
  spanHora.className = "event-time";
  const tsUtc = log.timestamp || new Date().toISOString();
  spanHora.textContent = formatearFechaLocal(tsUtc);
  spanHora.title = `UTC: ${tsUtc}`;
  head.append(spanTitulo, spanHora);

  const divDetalle = document.createElement("div");
  divDetalle.className = "event-detail";
  divDetalle.textContent = log.detalle || "";

  const divMeta = document.createElement("div");
  divMeta.className = "event-meta";
  divMeta.textContent = `Actor: ${log.actor || "sistema"} · Origen: ${log.origen || "servidor"}`;

  li.append(head, divDetalle, divMeta);
  return li;
}

function agregarLog(log) {
  if (!log) return;
  if (primerEvento) {
    eventFeed.innerHTML = "";
    primerEvento = false;
  }
  eventFeed.prepend(crearElementoLog(log));
  while (eventFeed.children.length > 35) {
    eventFeed.removeChild(eventFeed.lastChild);
  }
}

function renderizarLogsIniciales(logs) {
  if (!logs || !logs.length) return;
  eventFeed.innerHTML = "";
  primerEvento = false;
  logs.forEach((log) => {
    eventFeed.appendChild(crearElementoLog(log));
  });
}

function agregarEvento(titulo, detalle, timestamp, clase = "system") {
  agregarLog({
    timestamp: timestamp || new Date().toISOString().slice(11, 19) + "Z",
    nivel: clase === "deleted" ? "ERROR" : "INFO",
    evento: titulo,
    actor: navUsername.textContent || "sistema",
    origen: "Navegador",
    detalle,
  });
}

// --- Helper genérico para gráficas de barras y dona (actualización fluida en vivo) ---
function actualizarGrafica(canvasId, tipo, labels, values, colores, opcionesExtra = {}) {
  if (typeof Chart === "undefined") return;
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;

  const palette = colores || labels.map((_, idx) => PALETA[idx % PALETA.length]);

  if (charts[canvasId]) {
    const ch = charts[canvasId];
    ch.data.labels = labels;
    ch.data.datasets[0].data = values;
    ch.data.datasets[0].backgroundColor = palette;
    ch.update();
    return;
  }

  const esDona = tipo === "doughnut";
  const horizontal = Boolean(opcionesExtra.horizontal);

  charts[canvasId] = new Chart(canvas, {
    type: tipo,
    data: {
      labels,
      datasets: [
        {
          label: opcionesExtra.etiqueta || "Total",
          data: values,
          backgroundColor: palette,
          borderColor: esDona ? "#ffffff" : "transparent",
          borderWidth: esDona ? 3 : 0,
          borderRadius: esDona ? 0 : 8,
          hoverOffset: esDona ? 6 : 0,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      indexAxis: horizontal ? "y" : "x",
      cutout: esDona ? "60%" : undefined,
      plugins: {
        legend: {
          display: esDona,
          position: "bottom",
          labels: { boxWidth: 12, padding: 14, color: "#27272a", font: { weight: "600" } },
        },
        tooltip: {
          backgroundColor: "#18181b",
          titleColor: "#ffffff",
          bodyColor: "#f4f4f5",
          borderColor: "#3f3f46",
          borderWidth: 1,
          padding: 10,
        },
      },
      scales: esDona
        ? {}
        : {
            x: {
              beginAtZero: true,
              grid: { display: horizontal },
              ticks: { color: "#52525b" },
            },
            y: {
              beginAtZero: true,
              grid: { display: !horizontal },
              ticks: { color: "#27272a", autoSkip: false },
            },
          },
    },
  });
}

// --- Renderizado de mapas de calor (Canal x Tema y Día x Hora) ---
function renderizarMapaCalor(containerId, filas, columnas, matriz, rgbBase) {
  const contenedor = document.getElementById(containerId);
  if (!contenedor) return;

  let maxVal = 0;
  matriz.forEach((fila) => {
    fila.forEach((v) => {
      if (v > maxVal) maxVal = v;
    });
  });

  const tabla = document.createElement("table");
  tabla.className = "heatmap-table";

  const thead = document.createElement("thead");
  const trHead = document.createElement("tr");
  const thCorner = document.createElement("th");
  thCorner.textContent = "";
  trHead.appendChild(thCorner);

  columnas.forEach((col) => {
    const th = document.createElement("th");
    th.textContent = col.replace(/_/g, " ");
    trHead.appendChild(th);
  });
  thead.appendChild(trHead);
  tabla.appendChild(thead);

  const tbody = document.createElement("tbody");
  filas.forEach((filaLabel, rIdx) => {
    const tr = document.createElement("tr");
    const thRow = document.createElement("th");
    thRow.className = "row-label";
    thRow.textContent = filaLabel;
    tr.appendChild(thRow);

    const valoresFila = matriz[rIdx] || [];
    columnas.forEach((colLabel, cIdx) => {
      const val = valoresFila[cIdx] ?? 0;
      const td = document.createElement("td");
      td.className = "heatmap-cell";
      const ratio = maxVal > 0 ? val / maxVal : 0;
      const alpha = val === 0 ? 0.06 : 0.14 + ratio * 0.8;
      td.style.backgroundColor = `rgba(${rgbBase}, ${alpha.toFixed(2)})`;
      td.style.color = ratio > 0.5 ? "#ffffff" : val === 0 ? "#a1a1aa" : "#18181b";
      td.textContent = val;
      td.title = `${filaLabel} × ${colLabel}: ${val} interacciones`;
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });

  tabla.appendChild(tbody);
  contenedor.innerHTML = "";
  contenedor.appendChild(tabla);
}

// --- Renderizado dinámico de interacciones (REST inicial + WebSockets en vivo) ---
function renderizarInteracciones(resumen, animar = false) {
  if (!resumen) return;
  const k = resumen.kpis || {};

  kpiTotalInter.textContent = (resumen.total_interacciones ?? 0).toLocaleString("es-MX");
  kpiHuerfanas.textContent = `Registradas: ${k.registradas ?? 0} (${k.porcentaje_registradas ?? 0}%) · Huérfanas: ${k.huerfanas ?? 0} (${k.porcentaje_huerfanas ?? 0}%)`;

  kpiSentimiento.textContent =
    typeof k.sentimiento_promedio === "number" ? k.sentimiento_promedio.toFixed(4) : "—";
  const pol = resumen.polaridad_sentimiento || [];
  kpiPolaridad.textContent = `Positivas: ${pol[0]?.total ?? 0} · Neutras: ${pol[1]?.total ?? 0} · Negativas: ${pol[2]?.total ?? 0}`;

  kpiReacciones.textContent = (k.reacciones_totales ?? 0).toLocaleString("es-MX");
  kpiReaccionesProm.textContent = `Promedio por interacción: ${k.reacciones_promedio ?? 0}`;

  // Gráficas de barras (en tiempo real)
  const porCanal = resumen.por_canal || [];
  actualizarGrafica(
    "chart-inter-canal",
    "bar",
    porCanal.map((x) => x.categoria),
    porCanal.map((x) => x.total),
    null,
    { etiqueta: "Interacciones" }
  );

  const porTema = resumen.por_tema || [];
  actualizarGrafica(
    "chart-inter-tema",
    "bar",
    porTema.map((x) => formatearEtiqueta(x.categoria)),
    porTema.map((x) => x.total),
    null,
    { etiqueta: "Interacciones", horizontal: true }
  );

  const porEtiqueta = resumen.por_etiqueta || [];
  actualizarGrafica(
    "chart-inter-etiquetas",
    "bar",
    porEtiqueta.map((x) => formatearEtiqueta(x.categoria)),
    porEtiqueta.map((x) => x.total),
    porEtiqueta.map(() => "#7c3aed"),
    { etiqueta: "Menciones" }
  );

  // Gráficas de dona (en tiempo real)
  actualizarGrafica(
    "chart-inter-polaridad",
    "doughnut",
    pol.map((x) => x.categoria),
    pol.map((x) => x.total),
    ["#10b981", "#a1a1aa", "#e11d48"]
  );

  const porTipo = resumen.por_tipo || [];
  actualizarGrafica(
    "chart-inter-tipo",
    "doughnut",
    porTipo.map((x) => formatearEtiqueta(x.categoria)),
    porTipo.map((x) => x.total)
  );

  const porDisp = resumen.por_dispositivo || [];
  actualizarGrafica(
    "chart-inter-dispositivo",
    "doughnut",
    porDisp.map((x) => x.categoria),
    porDisp.map((x) => x.total),
    ["#7c3aed", "#ec4899", "#f59e0b", "#10b981"]
  );

  // Mapas de calor dinámicos (morado creador y fucsia vibrante)
  const hmCT = resumen.mapa_calor_canal_tema;
  if (hmCT) {
    const temasFormateados = hmCT.temas.map((t) => formatearEtiqueta(t));
    renderizarMapaCalor("heatmap-canal-tema", hmCT.canales, temasFormateados, hmCT.valores, "124, 58, 237");
  }

  const hmDH = resumen.mapa_calor_dia_hora;
  if (hmDH) {
    const horasCortas = hmDH.horas.map((h) => h.slice(0, 2));
    renderizarMapaCalor("heatmap-dia-hora", hmDH.dias, horasCortas, hmDH.valores, "236, 72, 153");
  }

  renderizarRecientes(resumen.ultimas_interacciones || []);
  if (animar) destellarCards();
}

// --- Renderizado histórico de usuarios (API REST) ---
function renderizarUsuarios(resumenU) {
  if (!resumenU) return;
  const k = resumenU.kpis || {};
  const p = resumenU.privacidad || {};
  const act = resumenU.totales_actividad || {};

  kpiUsuariosMini.textContent = (resumenU.total_usuarios ?? 0).toLocaleString("es-MX");
  kpiRiesgoMini.textContent = `En riesgo: ${k.en_riesgo ?? 0} (${k.tasa_riesgo_pct ?? 0}%) · Sin consentimiento: ${p.sin_consentimiento ?? 0}`;

  kpiUTotal.textContent = (resumenU.total_usuarios ?? 0).toLocaleString("es-MX");
  kpiUArtistas.textContent = `Artistas: ${k.artistas ?? 0} (${k.tasa_artistas_pct ?? 0}%)`;

  kpiURiesgo.textContent = `${k.en_riesgo ?? 0} (${k.tasa_riesgo_pct ?? 0}%)`;
  kpiUActivos.textContent = `Activos: ${k.activos ?? 0} · Inactivos: ${k.inactivos ?? 0}`;

  kpiUConsentimiento.textContent = `${p.tasa_consentimiento_pct ?? 0}%`;
  kpiUSinConsent.textContent = `Con permiso: ${p.con_consentimiento ?? 0} · Excluidos del mapa: ${p.sin_consentimiento ?? 0}`;

  kpiUSentimiento.textContent =
    typeof k.sentimiento_promedio === "number" ? k.sentimiento_promedio.toFixed(4) : "—";
  kpiUEventos.textContent = `Eventos asistidos: ${(act.eventos_asistidos ?? 0).toLocaleString("es-MX")} · Comisiones: ${(act.comisiones_compradas ?? 0).toLocaleString("es-MX")}`;

  const porEstatus = resumenU.por_estatus || [];
  actualizarGrafica(
    "chart-u-estatus",
    "doughnut",
    porEstatus.map((x) => formatearEtiqueta(x.categoria)),
    porEstatus.map((x) => x.total),
    porEstatus.map((x) => COLOR_ESTATUS[x.categoria] || "#94a3b8")
  );

  const porPlat = resumenU.por_plataforma || [];
  actualizarGrafica(
    "chart-u-plataforma",
    "bar",
    porPlat.map((x) => x.categoria),
    porPlat.map((x) => x.total),
    null,
    { etiqueta: "Miembros" }
  );

  const porInteres = resumenU.por_interes || [];
  actualizarGrafica(
    "chart-u-interes",
    "bar",
    porInteres.map((x) => x.categoria),
    porInteres.map((x) => x.total),
    porInteres.map(() => "#ec4899"),
    { etiqueta: "Miembros", horizontal: true }
  );

  const porEdad = resumenU.por_rango_edad || [];
  actualizarGrafica(
    "chart-u-edad",
    "doughnut",
    porEdad.map((x) => x.categoria),
    porEdad.map((x) => x.total),
    ["#7c3aed", "#ec4899", "#f59e0b", "#10b981"]
  );
}

function colorPorEventos(eventos) {
  if (eventos >= 3) return { color: "#7c3aed", radio: 6.5 };
  if (eventos >= 1) return { color: "#ec4899", radio: 6 };
  return { color: "#f59e0b", radio: 5 };
}

function filtrarPuntosMapa(puntos, filtro) {
  if (filtro === "eventos") return puntos.filter((p) => (p.eventos_asistidos ?? 0) > 0);
  if (filtro === "artistas") return puntos.filter((p) => Boolean(p.es_artista));
  if (filtro === "comisiones") return puntos.filter((p) => (p.comisiones_compradas ?? 0) > 0);
  return puntos;
}

function actualizarConteosFiltrosMapa(puntos) {
  const conteos = {
    todos: { id: "filter-map-todos", texto: "Todos", n: puntos.length },
    eventos: {
      id: "filter-map-eventos",
      texto: "Con eventos presenciales",
      n: puntos.filter((p) => (p.eventos_asistidos ?? 0) > 0).length,
    },
    artistas: {
      id: "filter-map-artistas",
      texto: "Artistas",
      n: puntos.filter((p) => Boolean(p.es_artista)).length,
    },
    comisiones: {
      id: "filter-map-comisiones",
      texto: "Compradores de comisiones",
      n: puntos.filter((p) => (p.comisiones_compradas ?? 0) > 0).length,
    },
  };
  Object.values(conteos).forEach(({ id, texto, n }) => {
    const btn = document.getElementById(id);
    if (btn) btn.textContent = `${texto} (${n})`;
  });
}

function pintarMarcadoresMapa() {
  if (!mapaLeaflet || !capaMarcadores) return;

  capaMarcadores.clearLayers();
  const puntos = filtrarPuntosMapa(puntosMapaTodos, filtroMapaActual);
  const bounds = [];

  // Dibujar primero los de 0 eventos para que los asistentes presenciales queden arriba y visibles
  const ordenados = [...puntos].sort((a, b) => (a.eventos_asistidos ?? 0) - (b.eventos_asistidos ?? 0));

  ordenados.forEach((p) => {
    const eventos = p.eventos_asistidos ?? 0;
    const comisiones = p.comisiones_compradas ?? 0;
    const { color, radio } = colorPorEventos(eventos);

    const marker = L.circleMarker([p.latitud, p.longitud], {
      radius: radio,
      fillColor: color,
      color: "#ffffff",
      weight: 1.2,
      fillOpacity: 0.9,
    });

    const popupNode = document.createElement("div");
    const strong = document.createElement("strong");
    strong.textContent = `${p.alias} (${p.id_usuario})`;
    const br1 = document.createElement("br");
    const loc = document.createTextNode(`${p.ciudad || ""}, ${p.estado || ""}, ${p.pais || ""}`);
    const br2 = document.createElement("br");
    const perfil = document.createTextNode(p.es_artista ? "Perfil: Artista / Creador" : "Perfil: Miembro");
    const br3 = document.createElement("br");
    const metrics = document.createTextNode(
      `Eventos asistidos: ${eventos} · Comisiones compradas: ${comisiones}`
    );
    popupNode.append(strong, br1, loc, br2, perfil, br3, metrics);

    marker.bindPopup(popupNode);
    marker.addTo(capaMarcadores);
    bounds.push([p.latitud, p.longitud]);
  });

  ultimosBoundsMapa = bounds;
  const tabHistorico = document.getElementById("tab-historico");
  if (bounds.length > 0 && tabHistorico && tabHistorico.classList.contains("active")) {
    mapaLeaflet.invalidateSize();
    mapaLeaflet.fitBounds(bounds, { padding: [30, 30], maxZoom: 5 });
  }
}

document.querySelectorAll(".filter-chip").forEach((btn) => {
  btn.addEventListener("click", () => {
    filtroMapaActual = btn.dataset.mapFilter || "todos";
    document.querySelectorAll(".filter-chip").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    pintarMarcadoresMapa();
  });
});

// --- Mapa geográfico Leaflet con privacidad obligatoria ---
function renderizarMapaUsuarios(datosMapa) {
  if (!datosMapa || typeof L === "undefined") return;

  if (!mapaLeaflet) {
    mapaLeaflet = L.map("users-map", { scrollWheelZoom: false }).setView([18.0, -82.0], 3);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 18,
    }).addTo(mapaLeaflet);
    capaMarcadores = L.layerGroup().addTo(mapaLeaflet);
  }

  puntosMapaTodos = datosMapa.puntos || [];
  actualizarConteosFiltrosMapa(puntosMapaTodos);
  pintarMarcadoresMapa();
}

function renderizarRecientes(items) {
  recentList.innerHTML = "";
  if (!items.length) {
    const li = document.createElement("li");
    li.className = "event-item system";
    li.textContent = "Sin interacciones registradas.";
    recentList.appendChild(li);
    return;
  }
  items.slice(0, 8).forEach((it) => {
    const li = document.createElement("li");
    li.className = "event-item system";

    const head = document.createElement("div");
    head.className = "event-head";
    const spanId = document.createElement("span");
    spanId.textContent = `${it._id} · ${it.canal} (${formatearEtiqueta(it.tipo)})`;
    const spanTs = document.createElement("span");
    spanTs.className = "event-time";
    spanTs.textContent = formatearFechaLocal(it.timestamp);
    if (it.timestamp) spanTs.title = `UTC: ${it.timestamp}`;
    head.append(spanId, spanTs);

    const detail = document.createElement("div");
    detail.className = "event-detail";
    const estadoUsr = it.usuario_registrado ? "Registrado" : "Huérfana";
    detail.textContent = `Usuario: ${it.id_usuario} (${estadoUsr}) · Tema: ${formatearEtiqueta(it.tema)} · Sentimiento: ${it.sentimiento} · Reacciones: ${it.reacciones_recibidas}`;

    li.append(head, detail);
    recentList.appendChild(li);
  });
}

async function fetchJsonAutenticado(url) {
  const resp = await fetch(url, { credentials: "same-origin" });
  if (resp.status === 401) {
    window.location.replace("/login");
    return null;
  }
  if (!resp.ok) {
    const errBody = await resp.json().catch(() => ({}));
    throw new Error(errBody.detail || `Error ${resp.status} al consultar ${url}`);
  }
  return resp.json();
}

function crearBadge(texto, colorClase) {
  const span = document.createElement("span");
  span.className = `mini-badge ${colorClase}`;
  span.textContent = texto;
  return span;
}

// --- Tabla detallada de Interacciones (GET /api/interacciones) ---
async function cargarTablaInteracciones() {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(interOffset) });
  if (fICanal.value) params.set("canal", fICanal.value);
  if (fITema.value) params.set("tema", fITema.value);
  if (fIEtiqueta.value) params.set("etiqueta", fIEtiqueta.value);
  if (fIRegistrado.value) params.set("usuario_registrado", fIRegistrado.value);
  if (fIDesde.value) {
    params.set("desde", new Date(`${fIDesde.value}T00:00:00`).toISOString());
  }
  if (fIHasta.value) {
    params.set("hasta", new Date(`${fIHasta.value}T23:59:59.999`).toISOString());
  }
  if (fIUsuario.value.trim()) params.set("busqueda", fIUsuario.value.trim());

  try {
    const data = await fetchJsonAutenticado(`/api/interacciones?${params.toString()}`);
    if (!data) return;

    interTotal = data.total ?? 0;
    const items = data.items || [];
    interTableCount.textContent = `${interTotal.toLocaleString("es-MX")} resultados`;
    interTbody.innerHTML = "";

    if (!items.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 11;
      td.className = "cell-muted";
      td.textContent = "No se encontraron interacciones con los filtros seleccionados.";
      tr.appendChild(td);
      interTbody.appendChild(tr);
      interPageInfo.textContent = "0 resultados";
    } else {
      items.forEach((it) => {
        const tr = document.createElement("tr");

        const tdId = document.createElement("td");
        tdId.className = "cell-mono";
        tdId.textContent = it._id;

        const tdFecha = document.createElement("td");
        tdFecha.className = "cell-mono";
        tdFecha.textContent = formatearFechaLocal(it.timestamp);
        if (it.timestamp) tdFecha.title = `UTC: ${it.timestamp}`;

        const tdUsr = document.createElement("td");
        const usrId = document.createElement("div");
        usrId.className = "cell-mono";
        usrId.textContent = it.id_usuario;
        tdUsr.append(
          usrId,
          crearBadge(it.usuario_registrado ? "Registrado" : "Huérfana", it.usuario_registrado ? "green" : "amber")
        );

        const tdCanal = document.createElement("td");
        tdCanal.textContent = it.canal;

        const tdTipo = document.createElement("td");
        tdTipo.textContent = formatearEtiqueta(it.tipo);

        const tdTema = document.createElement("td");
        tdTema.textContent = formatearEtiqueta(it.tema);

        const tdTexto = document.createElement("td");
        tdTexto.className = it.texto ? "cell-text" : "cell-muted";
        tdTexto.textContent = it.texto || "— (sin texto)";

        const tdSent = document.createElement("td");
        const s = Number(it.sentimiento ?? 0);
        const sClase = s > 0.05 ? "green" : s < -0.05 ? "red" : "gray";
        tdSent.appendChild(crearBadge(s.toFixed(2), sClase));

        const tdReacc = document.createElement("td");
        tdReacc.textContent = String(it.reacciones_recibidas ?? 0);

        const tdTags = document.createElement("td");
        const tags = it.etiquetas || [];
        if (tags.length) {
          tags.forEach((t) => tdTags.appendChild(crearBadge(formatearEtiqueta(t), "purple")));
        } else {
          tdTags.className = "cell-muted";
          tdTags.textContent = "—";
        }

        const tdDisp = document.createElement("td");
        tdDisp.textContent = it.dispositivo;

        tr.append(tdId, tdFecha, tdUsr, tdCanal, tdTipo, tdTema, tdTexto, tdSent, tdReacc, tdTags, tdDisp);
        interTbody.appendChild(tr);
      });

      const inicio = interOffset + 1;
      const fin = Math.min(interOffset + items.length, interTotal);
      interPageInfo.textContent = `Mostrando ${inicio}–${fin} de ${interTotal.toLocaleString("es-MX")}`;
    }

    interPrev.disabled = interOffset <= 0;
    interNext.disabled = interOffset + PAGE_SIZE >= interTotal;
  } catch (err) {
    interTbody.innerHTML = "";
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 11;
    td.className = "cell-muted";
    td.textContent = err.message;
    tr.appendChild(td);
    interTbody.appendChild(tr);
  }
}

// --- Tabla detallada de Usuarios (GET /api/usuarios) ---
async function cargarTablaUsuarios() {
  const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(usersOffset) });
  if (fUEstatus.value) params.set("estatus", fUEstatus.value);
  if (fUPlataforma.value) params.set("plataforma", fUPlataforma.value);
  if (fUInteres.value) params.set("interes", fUInteres.value);
  if (fUArtista.value) params.set("es_artista", fUArtista.value);
  if (fUConsentimiento.value) params.set("consentimiento", fUConsentimiento.value);

  try {
    const data = await fetchJsonAutenticado(`/api/usuarios?${params.toString()}`);
    if (!data) return;

    usersTotal = data.total ?? 0;
    const items = data.items || [];
    usersTableCount.textContent = `${usersTotal.toLocaleString("es-MX")} miembros`;
    usersTbody.innerHTML = "";

    if (!items.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 12;
      td.className = "cell-muted";
      td.textContent = "No se encontraron usuarios con los filtros seleccionados.";
      tr.appendChild(td);
      usersTbody.appendChild(tr);
      usersPageInfo.textContent = "0 miembros";
    } else {
      items.forEach((u) => {
        const tr = document.createElement("tr");

        const tdId = document.createElement("td");
        tdId.className = "cell-mono";
        tdId.textContent = u._id;

        const tdAlias = document.createElement("td");
        tdAlias.textContent = u.alias;

        const tdEst = document.createElement("td");
        const estClase = u.estatus === "activo" ? "green" : u.estatus === "en_riesgo" ? "amber" : "red";
        tdEst.appendChild(crearBadge(formatearEtiqueta(u.estatus), estClase));

        const tdPerf = document.createElement("td");
        tdPerf.appendChild(crearBadge(u.es_artista ? "Artista" : "Miembro", u.es_artista ? "purple" : "gray"));

        const tdPlat = document.createElement("td");
        tdPlat.textContent = u.plataforma_principal;

        const tdInt = document.createElement("td");
        tdInt.textContent = u.interes_principal;

        const tdEsp = document.createElement("td");
        tdEsp.textContent = u.especie_fursona;

        const tdEdad = document.createElement("td");
        tdEdad.textContent = u.rango_edad;

        const tdAct = document.createElement("td");
        tdAct.className = "cell-mono";
        tdAct.textContent = `${u.mensajes_30d}/${u.reacciones_30d} · ${u.eventos_asistidos}/${u.comisiones_compradas}`;

        const tdSent = document.createElement("td");
        const s = Number(u.sentimiento_promedio ?? 0);
        const sClase = s > 0.05 ? "green" : s < -0.05 ? "red" : "gray";
        tdSent.appendChild(crearBadge(s.toFixed(3), sClase));

        const tdUlt = document.createElement("td");
        tdUlt.className = "cell-mono";
        tdUlt.textContent = u.ultima_actividad || "—";

        const tdUbic = document.createElement("td");
        if (u.consentimiento_datos === "si" && u.ubicacion) {
          tdUbic.textContent = `${u.ubicacion.ciudad || ""}, ${u.ubicacion.pais || ""}`.replace(/^,\s*|,\s*$/g, "");
        } else {
          tdUbic.appendChild(crearBadge("Oculta por privacidad", "gray"));
        }

        tr.append(tdId, tdAlias, tdEst, tdPerf, tdPlat, tdInt, tdEsp, tdEdad, tdAct, tdSent, tdUlt, tdUbic);
        usersTbody.appendChild(tr);
      });

      const inicio = usersOffset + 1;
      const fin = Math.min(usersOffset + items.length, usersTotal);
      usersPageInfo.textContent = `Mostrando ${inicio}–${fin} de ${usersTotal.toLocaleString("es-MX")}`;
    }

    usersPrev.disabled = usersOffset <= 0;
    usersNext.disabled = usersOffset + PAGE_SIZE >= usersTotal;
  } catch (err) {
    usersTbody.innerHTML = "";
    const tr = document.createElement("tr");
    const td = document.createElement("td");
    td.colSpan = 12;
    td.className = "cell-muted";
    td.textContent = err.message;
    tr.appendChild(td);
    usersTbody.appendChild(tr);
  }
}

// Eventos de filtros y paginación — Interacciones
[fICanal, fITema, fIEtiqueta, fIRegistrado, fIDesde, fIHasta].forEach((el) => {
  el.addEventListener("change", () => {
    interOffset = 0;
    cargarTablaInteracciones();
  });
});

fIUsuario.addEventListener("input", () => {
  clearTimeout(debounceUsuarioTimer);
  debounceUsuarioTimer = setTimeout(() => {
    interOffset = 0;
    cargarTablaInteracciones();
  }, 300);
});

fILimpiar.addEventListener("click", () => {
  fICanal.value = "";
  fITema.value = "";
  fIEtiqueta.value = "";
  fIRegistrado.value = "";
  fIDesde.value = "";
  fIHasta.value = "";
  fIUsuario.value = "";
  interOffset = 0;
  cargarTablaInteracciones();
});

interPrev.addEventListener("click", () => {
  interOffset = Math.max(0, interOffset - PAGE_SIZE);
  cargarTablaInteracciones();
});

interNext.addEventListener("click", () => {
  if (interOffset + PAGE_SIZE < interTotal) {
    interOffset += PAGE_SIZE;
    cargarTablaInteracciones();
  }
});

// Eventos de filtros y paginación — Usuarios
[fUEstatus, fUPlataforma, fUInteres, fUArtista, fUConsentimiento].forEach((el) => {
  el.addEventListener("change", () => {
    usersOffset = 0;
    cargarTablaUsuarios();
  });
});

fULimpiar.addEventListener("click", () => {
  fUEstatus.value = "";
  fUPlataforma.value = "";
  fUInteres.value = "";
  fUArtista.value = "";
  fUConsentimiento.value = "";
  usersOffset = 0;
  cargarTablaUsuarios();
});

usersPrev.addEventListener("click", () => {
  usersOffset = Math.max(0, usersOffset - PAGE_SIZE);
  cargarTablaUsuarios();
});

usersNext.addEventListener("click", () => {
  if (usersOffset + PAGE_SIZE < usersTotal) {
    usersOffset += PAGE_SIZE;
    cargarTablaUsuarios();
  }
});

async function cargarDatosIniciales() {
  const perfil = await fetchJsonAutenticado("/api/auth/me");
  if (!perfil) return false;
  navUsername.textContent = perfil.username;
  navRole.textContent = perfil.rol;

  const [resumen, mapa, datosLogs] = await Promise.all([
    fetchJsonAutenticado("/api/analitica/resumen"),
    fetchJsonAutenticado("/api/analitica/mapa"),
    fetchJsonAutenticado("/api/logs?limit=30"),
  ]);

  if (!resumen) return false;
  renderizarUsuarios(resumen.usuarios);
  renderizarInteracciones(resumen.interacciones, false);
  if (mapa) renderizarMapaUsuarios(mapa);
  if (datosLogs && datosLogs.logs) renderizarLogsIniciales(datosLogs.logs);

  await Promise.all([cargarTablaInteracciones(), cargarTablaUsuarios()]);
  return true;
}

function conectarWebSocket() {
  const protocolo = window.location.protocol === "https:" ? "wss" : "ws";
  const url = `${protocolo}://${window.location.host}/ws/interacciones`;
  actualizarEstadoWS("WebSocket: Conectando...", "warn");

  socket = new WebSocket(url);

  socket.addEventListener("open", () => {
    actualizarEstadoWS("WebSocket: Conectado", "");
    if (fueReconexion) {
      socket.send(JSON.stringify({ accion: "sincronizar" }));
      fueReconexion = false;
    }
    clearInterval(pingTimer);
    pingTimer = setInterval(() => {
      if (socket && socket.readyState === WebSocket.OPEN) {
        socket.send(JSON.stringify({ accion: "ping" }));
      }
    }, 30000);
  });

  socket.addEventListener("message", (event) => {
    const data = JSON.parse(event.data);
    const tipo = data.tipo_evento;

    if (tipo === "conectado") {
      if (data.log) {
        agregarLog(data.log);
      } else {
        agregarEvento(
          "WS_CONECTADO",
          `Sesión autenticada como ${data.usuario} · Clientes activos: ${data.clientes_activos}`,
          data.timestamp_evento,
          "system"
        );
      }
    } else if (tipo === "nuevo_log") {
      if (data.log) agregarLog(data.log);
    } else if (tipo === "pong") {
      // Keep-alive silencioso: mantiene viva la conexión sin ensuciar la bitácora visual
      return;
    } else if (tipo === "sincronizacion") {
      renderizarInteracciones(data.resumen, true);
      cargarTablaInteracciones();
      const msg = `Total actual: ${data.resumen.total_interacciones} interacciones`;
      agregarEvento("WS_SINCRONIZACION", msg, data.timestamp_evento, "system");
      mostrarToast("Sincronizado desde Astra DB", msg, "updated");
    } else if (tipo === "interaccion_creada") {
      renderizarInteracciones(data.resumen, true);
      cargarTablaInteracciones();
      const it = data.interaccion;
      const msg = `${it.canal} · ${it.tema} · Sentimiento ${it.sentimiento} · Total: ${data.resumen.total_interacciones}`;
      if (data.log) agregarLog(data.log);
      else agregarEvento(`POST · Nueva interacción ${it._id}`, msg, data.timestamp_evento, "created");
      mostrarToast(`POST · Nueva interacción ${it._id}`, msg, "created");
    } else if (tipo === "interaccion_actualizada") {
      renderizarInteracciones(data.resumen, true);
      cargarTablaInteracciones();
      const it = data.interaccion;
      const msg = `${it.canal} · ${it.tema} · Sentimiento ${it.sentimiento} · Reacciones: ${it.reacciones_recibidas}`;
      if (data.log) agregarLog(data.log);
      else agregarEvento(`PUT/PATCH · Interacción actualizada ${it._id}`, msg, data.timestamp_evento, "updated");
      mostrarToast(`PUT/PATCH · Actualizada ${it._id}`, msg, "updated");
    } else if (tipo === "interaccion_eliminada") {
      renderizarInteracciones(data.resumen, true);
      cargarTablaInteracciones();
      const msg = `Total ahora: ${data.resumen.total_interacciones} interacciones`;
      if (data.log) agregarLog(data.log);
      else agregarEvento(`DELETE · Interacción eliminada ${data.id_interaccion}`, msg, data.timestamp_evento, "deleted");
      mostrarToast(`DELETE · Eliminada ${data.id_interaccion}`, msg, "deleted");
    }
  });

  socket.addEventListener("close", (event) => {
    clearInterval(pingTimer);
    if (cerrandoSesion) return;
    if (event.code === 1008) {
      window.location.replace("/login");
      return;
    }
    actualizarEstadoWS("WebSocket: Reconectando...", "error");
    fueReconexion = true;
    setTimeout(conectarWebSocket, 3000);
  });
}

logoutBtn.addEventListener("click", async () => {
  cerrandoSesion = true;
  logoutBtn.disabled = true;
  if (socket) socket.close();
  try {
    await fetch("/api/auth/logout", {
      method: "POST",
      credentials: "same-origin",
    });
  } finally {
    window.location.replace("/login");
  }
});

(async () => {
  try {
    const ok = await cargarDatosIniciales();
    if (ok) conectarWebSocket();
  } catch (err) {
    agregarEvento("Error de carga inicial", err.message, null, "deleted");
  }
})();
