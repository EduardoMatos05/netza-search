const state = {
  q: "*:*",
  categoria: null,
  tipo_documento: null,
  dominio: null,
  anio: null,
  anio_desde: null,
  anio_hasta: null,
  peso_titulo: 4.0,
  peso_resumen: 2.0,
  peso_contenido: 1.0,
  orden: "relevancia",
  rows: 10,
  page: 1,
};

let activeSuggestionIndex = -1;

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function buildParams() {
  const params = new URLSearchParams();
  params.set("q", state.q || "*:*");
  params.set("peso_titulo", String(state.peso_titulo));
  params.set("peso_resumen", String(state.peso_resumen));
  params.set("peso_contenido", String(state.peso_contenido));
  params.set("orden", state.orden);
  params.set("rows", String(state.rows));
  params.set("start", String((state.page - 1) * state.rows));
  if (state.categoria) params.set("categoria", state.categoria);
  if (state.tipo_documento) params.set("tipo_documento", state.tipo_documento);
  if (state.dominio) params.set("dominio", state.dominio);
  if (state.anio) params.set("anio", state.anio);
  if (state.anio_desde) params.set("anio_desde", state.anio_desde);
  if (state.anio_hasta) params.set("anio_hasta", state.anio_hasta);
  return params;
}

async function cargarEstado() {
  const el = $("solr-status");
  try {
    const resp = await fetch("/api/estado");
    const data = await resp.json();
    if (resp.ok && data.solr_activo) {
      el.textContent = `Apache Solr · ${data.total_documentos} documentos indexados`;
    } else {
      el.textContent = "Solr sin respuesta";
    }
  } catch {
    el.textContent = "Sin conexión con Solr";
  }
}

async function ejecutarBusqueda(resetPage = false) {
  if (resetPage) state.page = 1;
  const params = buildParams();
  renderActiveFilters();

  const resp = await fetch(`/api/buscar?${params.toString()}`);
  if (!resp.ok) {
    $("results-meta").textContent = "No fue posible consultar el índice.";
    $("results-list").innerHTML = "";
    $("pagination").classList.add("hidden");
    return;
  }
  const data = await resp.json();
  renderSpellcheck(data.correcciones);
  renderFacets(data.facetas);
  renderResults(data);
  renderPagination(data.total);
}

function renderActiveFilters() {
  const container = $("active-filters");
  const rangoAnio =
    state.anio_desde || state.anio_hasta
      ? `${state.anio_desde || "…"}–${state.anio_hasta || "…"}`
      : null;
  const active = [
    ["categoria", "Categoría", state.categoria],
    ["anio", "Año", state.anio],
    ["rango_anio", "Año", rangoAnio],
    ["tipo_documento", "Formato", state.tipo_documento],
    ["dominio", "Fuente", state.dominio],
  ].filter(([, , val]) => Boolean(val));

  if (!active.length) {
    container.classList.add("hidden");
    container.innerHTML = "";
    return;
  }
  container.classList.remove("hidden");
  container.innerHTML = active
    .map(
      ([key, label, val]) =>
        `<span class="filter-tag">${escapeHtml(label)}: ${escapeHtml(val)}
         <button type="button" data-clear="${key}" aria-label="Quitar filtro">&times;</button></span>`
    )
    .join("");

  container.querySelectorAll("button[data-clear]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.clear === "rango_anio") {
        state.anio_desde = null;
        state.anio_hasta = null;
        $("anio-desde").value = "";
        $("anio-hasta").value = "";
      } else {
        state[btn.dataset.clear] = null;
      }
      ejecutarBusqueda(true);
    });
  });
}

function renderSpellcheck(corr) {
  const banner = $("spellcheck-banner");
  const opciones = corr?.quizas_quisiste_decir || [];
  if (!opciones.length) {
    banner.classList.add("hidden");
    banner.innerHTML = "";
    return;
  }
  banner.classList.remove("hidden");
  banner.innerHTML =
    `¿Quizás quisiste decir ` +
    opciones
      .map((sug) => `<a data-spell="${escapeHtml(sug)}">${escapeHtml(sug)}</a>`)
      .join(", ") +
    `?`;

  banner.querySelectorAll("a[data-spell]").forEach((a) => {
    a.addEventListener("click", () => {
      state.q = a.dataset.spell;
      $("search-input").value = state.q;
      ejecutarBusqueda(true);
    });
  });
}

function renderFacets(facetas) {
  const container = $("facets-container");
  const grupos = [
    ["categoria", "Categoría", facetas.categoria || []],
    ["tipo_documento", "Formato", facetas.tipo_documento || []],
    ["dominio", "Fuente", facetas.dominio || []],
  ];

  const html = grupos
    .filter(([, , items]) => items.length > 0)
    .map(
      ([key, titulo, items]) => `
      <div class="facet-group">
        <h3 class="facet-heading">${escapeHtml(titulo)}</h3>
        ${items
          .map(
            (it) => `
          <button type="button" class="facet-item" data-facet="${key}" data-val="${escapeHtml(it.valor)}">
            <span class="facet-name">${escapeHtml(it.valor)}</span>
            <span class="facet-count">${it.conteo}</span>
          </button>`
          )
          .join("")}
      </div>`
    )
    .join("");

  container.innerHTML = html || '<p class="muted">Sin filtros para esta consulta.</p>';
  container.querySelectorAll(".facet-item").forEach((btn) => {
    btn.addEventListener("click", () => {
      state[btn.dataset.facet] = btn.dataset.val;
      ejecutarBusqueda(true);
    });
  });

  const yearList = $("year-facets-list");
  const anios = facetas.anio || [];
  yearList.innerHTML = anios.length
    ? anios
        .map(
          (it) => `
        <button type="button" class="facet-item" data-year="${escapeHtml(it.valor)}">
          <span class="facet-name mono">${escapeHtml(it.valor)}</span>
          <span class="facet-count">${it.conteo}</span>
        </button>`
        )
        .join("")
    : '<p class="muted">Sin años disponibles.</p>';

  yearList.querySelectorAll("button[data-year]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.anio = btn.dataset.year;
      state.anio_desde = null;
      state.anio_hasta = null;
      $("anio-desde").value = "";
      $("anio-hasta").value = "";
      ejecutarBusqueda(true);
    });
  });
}

function renderResults(data) {
  const inicio = data.total === 0 ? 0 : data.start + 1;
  const fin = Math.min(data.start + data.resultados.length, data.total);
  $("results-meta").textContent =
    data.total === 0
      ? "0 resultados"
      : `${data.total} resultados · Mostrando ${inicio}–${fin} (${data.tiempo_ms} ms)`;

  const list = $("results-list");
  if (!data.resultados.length) {
    list.innerHTML = `<p class="empty-state">No hay coincidencias para «${escapeHtml(data.consulta)}».</p>`;
    return;
  }

  list.innerHTML = data.resultados
    .map((doc) => {
      const urlStr = String(doc.url || "");
      const esEnlace = urlStr.startsWith("http") || urlStr.startsWith("/api/archivos/");
      const esLocal = urlStr.startsWith("/api/archivos/");
      const tituloHtml = esEnlace
        ? `<a href="${escapeHtml(urlStr)}" target="_blank" rel="noopener">${escapeHtml(doc.titulo)}</a>`
        : escapeHtml(doc.titulo);

      const metaParts = [doc.categoria || "General", doc.tipo_documento || "HTML", doc.anio]
        .filter(Boolean)
        .map(escapeHtml)
        .join(" · ");

      const descargarHtml = esLocal
        ? `<a class="text-action" href="${escapeHtml(urlStr)}?descargar=true">Descargar</a>`
        : "";

      return `
        <article class="result-item">
          <h3 class="result-title">${tituloHtml}</h3>
          <div class="result-url">${escapeHtml(esLocal ? decodeURIComponent(urlStr.split("/").pop()) : urlStr)}</div>
          <p class="result-snippet">${doc.snippet}</p>
          <div class="result-meta-row">
            <span class="result-taxonomy">${metaParts}</span>
            <div class="result-actions">
              <span class="result-score" title="Puntuación de relevancia">${Number(doc.score).toFixed(2)}</span>
              ${descargarHtml}
            </div>
          </div>
        </article>`;
    })
    .join("");
}

function renderPagination(total) {
  const nav = $("pagination");
  const totalPages = Math.ceil(total / state.rows);
  if (totalPages <= 1) {
    nav.classList.add("hidden");
    nav.innerHTML = "";
    return;
  }

  nav.classList.remove("hidden");
  const buttons = [];
  buttons.push(
    `<button type="button" class="page-btn" data-page="${state.page - 1}" ${state.page <= 1 ? "disabled" : ""}>Anterior</button>`
  );

  for (let p = 1; p <= totalPages; p++) {
    buttons.push(
      `<button type="button" class="page-btn ${p === state.page ? "active" : ""}" data-page="${p}" ${p === state.page ? 'aria-current="page"' : ""}>${p}</button>`
    );
  }

  buttons.push(
    `<button type="button" class="page-btn" data-page="${state.page + 1}" ${state.page >= totalPages ? "disabled" : ""}>Siguiente</button>`
  );

  nav.innerHTML = buttons.join("");
  nav.querySelectorAll("button[data-page]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = parseInt(btn.dataset.page, 10);
      if (target >= 1 && target <= totalPages && target !== state.page) {
        state.page = target;
        ejecutarBusqueda(false);
        window.scrollTo({ top: 0, behavior: "smooth" });
      }
    });
  });
}

// Autocompletado en vivo
let suggestTimer = null;

function ocultarSugerencias() {
  const list = $("suggestions-list");
  list.classList.add("hidden");
  list.innerHTML = "";
  activeSuggestionIndex = -1;
}

function seleccionarSugerencia(texto) {
  $("search-input").value = texto;
  state.q = texto;
  ocultarSugerencias();
  ejecutarBusqueda(true);
}

$("search-input").addEventListener("input", (e) => {
  const val = e.target.value.trim();
  clearTimeout(suggestTimer);

  // Requerir al menos 2 caracteres
  if (val.length < 2) {
    ocultarSugerencias();
    return;
  }

  suggestTimer = setTimeout(async () => {
    try {
      const resp = await fetch(`/api/sugerencias?q=${encodeURIComponent(val)}`);
      if (!resp.ok) return;
      const data = await resp.json();
      const items = data.sugerencias || [];
      const list = $("suggestions-list");
      if (!items.length) {
        ocultarSugerencias();
        return;
      }
      activeSuggestionIndex = -1;
      list.innerHTML = items.map((s) => `<li role="option">${escapeHtml(s)}</li>`).join("");
      list.classList.remove("hidden");
      list.querySelectorAll("li").forEach((li) => {
        li.addEventListener("mousedown", (ev) => {
          ev.preventDefault();
          seleccionarSugerencia(li.textContent);
        });
      });
    } catch {
      ocultarSugerencias();
    }
  }, 100);
});

$("search-input").addEventListener("keydown", (e) => {
  const list = $("suggestions-list");
  if (list.classList.contains("hidden")) return;
  const items = Array.from(list.querySelectorAll("li"));
  if (!items.length) return;

  if (e.key === "ArrowDown") {
    e.preventDefault();
    activeSuggestionIndex = (activeSuggestionIndex + 1) % items.length;
    items.forEach((li, idx) => li.classList.toggle("active", idx === activeSuggestionIndex));
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    activeSuggestionIndex = (activeSuggestionIndex - 1 + items.length) % items.length;
    items.forEach((li, idx) => li.classList.toggle("active", idx === activeSuggestionIndex));
  } else if (e.key === "Enter" && activeSuggestionIndex >= 0) {
    e.preventDefault();
    seleccionarSugerencia(items[activeSuggestionIndex].textContent);
  } else if (e.key === "Escape") {
    ocultarSugerencias();
  }
});

// Popover de sintaxis
$("btn-syntax").addEventListener("click", (e) => {
  e.stopPropagation();
  const pop = $("syntax-popover");
  const willShow = pop.classList.contains("hidden");
  pop.classList.toggle("hidden", !willShow);
  $("btn-syntax").setAttribute("aria-expanded", String(willShow));
});

document.addEventListener("click", (e) => {
  if (!e.target.closest(".search-input-wrap")) {
    ocultarSugerencias();
  }
  if (!e.target.closest(".syntax-wrap")) {
    $("syntax-popover").classList.add("hidden");
    $("btn-syntax").setAttribute("aria-expanded", "false");
  }
});

$("brand-reset").addEventListener("click", (e) => {
  e.preventDefault();
  state.q = "*:*";
  state.categoria = null;
  state.tipo_documento = null;
  state.dominio = null;
  state.anio = null;
  state.anio_desde = null;
  state.anio_hasta = null;
  $("anio-desde").value = "";
  $("anio-hasta").value = "";
  $("search-input").value = "";
  ejecutarBusqueda(true);
});

$("year-range-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const errEl = $("year-error");
  const desde = $("anio-desde").value.trim();
  const hasta = $("anio-hasta").value.trim();

  if (desde && hasta && parseInt(desde, 10) > parseInt(hasta, 10)) {
    errEl.textContent = "El año inicial debe ser menor o igual al final.";
    errEl.classList.remove("hidden");
    return;
  }

  errEl.textContent = "";
  errEl.classList.add("hidden");
  state.anio = null;
  state.anio_desde = desde || null;
  state.anio_hasta = hasta || null;
  ejecutarBusqueda(true);
});

$("search-form").addEventListener("submit", (e) => {
  e.preventDefault();
  ocultarSugerencias();
  state.q = $("search-input").value.trim() || "*:*";
  ejecutarBusqueda(true);
});

$("sort-select").addEventListener("change", (e) => {
  state.orden = e.target.value;
  ejecutarBusqueda(true);
});

// Sliders de pesos de relevancia
[
  ["peso-titulo", "val-titulo", "peso_titulo"],
  ["peso-resumen", "val-resumen", "peso_resumen"],
  ["peso-contenido", "val-contenido", "peso_contenido"],
].forEach(([inputId, labelId, key]) => {
  $(inputId).addEventListener("input", (e) => {
    state[key] = parseFloat(e.target.value);
    $(labelId).textContent = state[key].toFixed(1);
  });
  $(inputId).addEventListener("change", () => ejecutarBusqueda(true));
});

// Modales
$("btn-open-tools").addEventListener("click", () => $("modal-tools").classList.remove("hidden"));
document.querySelectorAll("[data-close]").forEach((btn) => {
  btn.addEventListener("click", () => $(btn.dataset.close).classList.add("hidden"));
});

// Rastreador HTML
$("crawler-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const out = $("crawl-result");
  out.textContent = "Rastreando páginas…";
  try {
    const resp = await fetch("/api/crawler", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        seed_url: $("crawl-seed").value.trim(),
        max_paginas: parseInt($("crawl-max").value, 10),
        max_profundidad: parseInt($("crawl-depth").value, 10),
      }),
    });
    const data = await resp.json();
    out.textContent = resp.ok ? data.mensaje : (data.detail || "Error en el rastreo.");
    if (resp.ok) {
      await cargarEstado();
      await ejecutarBusqueda(true);
    }
  } catch {
    out.textContent = "Error de conexión.";
  }
});

// Importación PDF/DOCX
$("upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fileInput = $("upload-file");
  const out = $("upload-result");
  if (!fileInput.files.length) return;
  const fd = new FormData();
  fd.append("archivo", fileInput.files[0]);
  out.textContent = "Importando documento…";
  try {
    const resp = await fetch("/api/importar", { method: "POST", body: fd });
    const data = await resp.json();
    out.textContent = resp.ok ? data.mensaje : (data.detail || "Error al importar.");
    if (resp.ok) {
      await cargarEstado();
      await ejecutarBusqueda(true);
    }
  } catch {
    out.textContent = "Error al subir el archivo.";
  }
});

// Analizador de texto
$("analyze-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const texto = $("analyze-input").value.trim();
  const out = $("analyze-result");
  const resp = await fetch(`/api/analizar?texto=${encodeURIComponent(texto)}`);
  const data = await resp.json();
  if (!resp.ok) {
    out.textContent = "Error al analizar.";
    return;
  }
  out.innerHTML = (data.consulta_con_sinonimos || [])
    .map(
      (p) =>
        `<div class="analysis-step"><code>${escapeHtml(p.filtro)}</code> → ${p.tokens
          .map((t) => `<code>${escapeHtml(t)}</code>`)
          .join(" ")}</div>`
    )
    .join("");
});

cargarEstado();
ejecutarBusqueda(true);
