"""
Backend FastAPI
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import requests
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "crawler"))

from crawler import SEED_DEFAULT, SOLR_URL_DEFAULT, crawlear, indexar_en_solr  # noqa: E402
from importar_docs import UPLOADS_DIR, extraer_archivo  # noqa: E402

SOLR_URL = os.getenv("SOLR_URL", SOLR_URL_DEFAULT)
STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="Netza-Search",
    description="Sistema de búsqueda y recuperación de información en español (Apache Solr).",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class CrawlerRequest(BaseModel):
    seed_url: str = Field(default=SEED_DEFAULT)
    max_paginas: int = Field(default=30, ge=1, le=200)
    max_profundidad: int = Field(default=2, ge=0, le=3)


def _solr_get(path: str, params: dict[str, Any] | list[tuple[str, Any]]) -> requests.Response:
    try:
        resp = requests.get(f"{SOLR_URL}{path}", params=params, timeout=15)
        resp.raise_for_status()
        return resp
    except requests.RequestException as exc:
        raise HTTPException(status_code=503, detail=f"Error al comunicar con Apache Solr: {exc}") from exc


def _parse_facet_list(raw: list[Any]) -> list[dict[str, Any]]:
    items = []
    for i in range(0, len(raw), 2):
        valor, conteo = raw[i], raw[i + 1]
        if conteo > 0:
            items.append({"valor": valor, "conteo": conteo})
    return items


def _extract_spellcheck(spell_data: dict[str, Any]) -> dict[str, Any]:
    collations: list[str] = []
    raw_collations = spell_data.get("collations", [])
    for i in range(0, len(raw_collations), 2):
        key = raw_collations[i]
        val = raw_collations[i + 1]
        if key == "collation":
            if isinstance(val, str):
                collations.append(val)
            elif isinstance(val, dict) and "collationQuery" in val:
                collations.append(val["collationQuery"])

    sugerencias_termino: dict[str, list[str]] = {}
    raw_sugg = spell_data.get("suggestions", [])
    for i in range(0, len(raw_sugg), 2):
        termino = raw_sugg[i]
        info = raw_sugg[i + 1]
        if isinstance(info, dict) and "suggestion" in info:
            sugerencias_termino[termino] = [
                s["word"] if isinstance(s, dict) else s for s in info["suggestion"]
            ]

    return {
        "correcto": bool(spell_data.get("correctlySpelled", True)),
        "quizas_quisiste_decir": collations,
        "por_termino": sugerencias_termino,
    }


def _extract_val(val: Any) -> Any:
    if hasattr(val, "default"):
        return val.default
    return val


SORT_OPTIONS: dict[str, str] = {
    "relevancia": "score desc",
    "recientes": "anio desc, fecha_indexado desc, score desc",
    "antiguos": "anio asc, fecha_indexado asc, score desc",
}


def _build_search_params(
    q: str,
    peso_titulo: float,
    peso_resumen: float,
    peso_contenido: float,
    categoria: str | None,
    tipo_documento: str | None,
    dominio: str | None,
    anio: int | None,
    anio_desde: int | None,
    anio_hasta: int | None,
    orden: str,
    rows: int,
    start: int,
    wt: str = "json",
) -> list[tuple[str, Any]]:
    w_t = float(_extract_val(peso_titulo) or 4.0)
    w_r = float(_extract_val(peso_resumen) or 2.0)
    w_c = float(_extract_val(peso_contenido) or 1.0)
    r_rows = int(_extract_val(rows) or 10)
    r_start = int(_extract_val(start) or 0)
    cat = _extract_val(categoria)
    tdoc = _extract_val(tipo_documento)
    dom = _extract_val(dominio)
    yr = _extract_val(anio)
    yr_from = _extract_val(anio_desde)
    yr_to = _extract_val(anio_hasta)
    ord_key = str(_extract_val(orden) or "relevancia")
    sort_expr = SORT_OPTIONS.get(ord_key, SORT_OPTIONS["relevancia"])

    consulta = q.strip() or "*:*"
    qf = f"titulo^{w_t} resumen^{w_r} contenido^{w_c}"
    pf = f"titulo^{w_t * 1.5} resumen^{w_r * 1.2} contenido^{w_c * 1.2}"

    params: list[tuple[str, Any]] = [
        ("q", consulta),
        ("defType", "edismax"),
        ("qf", qf),
        ("pf", pf),
        ("sort", sort_expr),
        ("lowercaseOperators", "false"),
        ("rows", r_rows),
        ("start", r_start),
        ("fl", "id,titulo,url,resumen,categoria,tipo_documento,dominio,anio,profundidad,fecha_indexado,score"),
        ("hl", "true"),
        ("hl.method", "unified"),
        ("hl.fl", "contenido,resumen"),
        ("hl.snippets", 2),
        ("hl.fragsize", 190),
        ("hl.tag.pre", "<mark>"),
        ("hl.tag.post", "</mark>"),
        ("facet", "true"),
        ("facet.mincount", 1),
        ("facet.limit", 12),
        ("facet.field", "categoria"),
        ("facet.field", "tipo_documento"),
        ("facet.field", "dominio"),
        ("facet.field", "anio"),
        ("spellcheck", "true"),
        ("spellcheck.collate", "true"),
        ("spellcheck.maxCollations", 3),
        ("wt", wt),
    ]

    if cat:
        params.append(("fq", f'categoria:"{cat}"'))
    if tdoc:
        params.append(("fq", f'tipo_documento:"{tdoc}"'))
    if dom:
        params.append(("fq", f'dominio:"{dom}"'))
    if yr is not None:
        params.append(("fq", f"anio:{yr}"))
    elif yr_from is not None or yr_to is not None:
        if yr_from is not None and yr_to is not None and yr_from > yr_to:
            raise HTTPException(status_code=400, detail="El año inicial debe ser menor o igual al año final.")
        desde = str(yr_from) if yr_from is not None else "*"
        hasta = str(yr_to) if yr_to is not None else "*"
        params.append(("fq", f"anio:[{desde} TO {hasta}]"))

    return params


@app.get("/")
def inicio() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/estado")
def estado() -> dict[str, Any]:
    resp = _solr_get("/select", {"q": "*:*", "rows": 0, "wt": "json"}).json()
    return {
        "solr_activo": True,
        "core": "briw",
        "total_documentos": resp.get("response", {}).get("numFound", 0),
    }


@app.get("/api/buscar")
def buscar(
    q: str = Query(default="*:*", description="Consulta en español (soporta AND, OR, NOT y frases)"),
    peso_titulo: float = Query(default=4.0, ge=0.1, le=20.0),
    peso_resumen: float = Query(default=2.0, ge=0.1, le=20.0),
    peso_contenido: float = Query(default=1.0, ge=0.1, le=20.0),
    categoria: str | None = Query(default=None),
    tipo_documento: str | None = Query(default=None),
    dominio: str | None = Query(default=None),
    anio: int | None = Query(default=None),
    anio_desde: int | None = Query(default=None),
    anio_hasta: int | None = Query(default=None),
    orden: str = Query(default="relevancia"),
    rows: int = Query(default=10, ge=1, le=50),
    start: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    params = _build_search_params(
        q, peso_titulo, peso_resumen, peso_contenido,
        categoria, tipo_documento, dominio, anio, anio_desde, anio_hasta, orden,
        rows, start, wt="json",
    )
    data = _solr_get("/select", params).json()

    docs = data.get("response", {}).get("docs", [])
    hl = data.get("highlighting", {})
    resultados = []
    for doc in docs:
        doc_hl = hl.get(doc["id"], {})
        snippets = doc_hl.get("contenido") or doc_hl.get("resumen") or []
        snippet = " ... ".join(snippets) if snippets else doc.get("resumen", "")
        resultados.append({
            **doc,
            "snippet": snippet,
            "score": round(float(doc.get("score", 0.0)), 4),
        })

    facet_fields = data.get("facet_counts", {}).get("facet_fields", {})
    anios = sorted(
        _parse_facet_list(facet_fields.get("anio", [])),
        key=lambda item: int(item["valor"]),
        reverse=True,
    )
    facetas = {
        "categoria": _parse_facet_list(facet_fields.get("categoria", [])),
        "tipo_documento": _parse_facet_list(facet_fields.get("tipo_documento", [])),
        "dominio": _parse_facet_list(facet_fields.get("dominio", [])),
        "anio": anios,
    }

    correcciones = _extract_spellcheck(data.get("spellcheck", {}))

    return {
        "consulta": q,
        "total": data.get("response", {}).get("numFound", 0),
        "rows": rows,
        "start": start,
        "tiempo_ms": data.get("responseHeader", {}).get("QTime", 0),
        "pesos": {"titulo": peso_titulo, "resumen": peso_resumen, "contenido": peso_contenido},
        "resultados": resultados,
        "facetas": facetas,
        "correcciones": correcciones,
    }


@app.get("/api/sugerencias")
def sugerencias(q: str = Query(default="", min_length=1)) -> dict[str, Any]:
    """Autocompletado usando SuggestComponent y prefijos del índice."""
    texto = q.strip()
    if len(texto) < 2:
        return {"q": q, "sugerencias": []}

    partes = texto.split()
    ultima = partes[-1].lower()
    prefijo_previo = " ".join(partes[:-1])

    resultados: list[str] = []
    vistos: set[str] = set()

    # 1. Prioridad: términos del índice que EMPIECEN exactamente con el prefijo ingresado
    if len(ultima) >= 2:
        f_data = _solr_get(
            "/select",
            {
                "q": "*:*",
                "rows": 0,
                "facet": "true",
                "facet.field": "spellcheck_text",
                "facet.prefix": ultima,
                "facet.limit": 10,
                "facet.mincount": 1,
                "wt": "json",
            },
        ).json()
        raw_terms = f_data.get("facet_counts", {}).get("facet_fields", {}).get("spellcheck_text", [])
        for i in range(0, len(raw_terms), 2):
            palabra = raw_terms[i]
            candidato = f"{prefijo_previo} {palabra}".strip() if prefijo_previo else palabra
            clave = candidato.lower()
            if clave not in vistos and clave != texto.lower():
                vistos.add(clave)
                resultados.append(candidato)
                if len(resultados) >= 6:
                    break

    # 2. Complemento: SuggestComponent sobre títulos completos
    data = _solr_get(
        "/suggest",
        {
            "suggest": "true",
            "suggest.dictionary": "esSuggester",
            "suggest.q": texto,
            "suggest.count": 8,
            "wt": "json",
        },
    ).json()

    bloque = data.get("suggest", {}).get("esSuggester", {})
    for val in bloque.values():
        if isinstance(val, dict) and "suggestions" in val:
            for item in val["suggestions"]:
                termino = item["term"].strip()
                clave = termino.lower()
                if termino and clave not in vistos and clave != texto.lower():
                    vistos.add(clave)
                    resultados.append(termino)
                    if len(resultados) >= 8:
                        break
            break

    return {"q": q, "sugerencias": resultados[:8]}


@app.get("/api/analizar")
def analizar_texto(texto: str = Query(..., min_length=1)) -> dict[str, Any]:
    """Analiza texto con el tipo text_es de Solr."""
    data = _solr_get(
        "/analysis/field",
        {
            "analysis.fieldtype": "text_es",
            "analysis.fieldvalue": texto,
            "analysis.query": texto,
            "wt": "json",
        },
    ).json()

    def _simplificar(pasos: list[Any]) -> list[dict[str, Any]]:
        resultado = []
        for i in range(0, len(pasos), 2):
            nombre = str(pasos[i]).split(".")[-1]
            tokens = [t.get("text", "") for t in pasos[i + 1]] if isinstance(pasos[i + 1], list) else []
            resultado.append({"filtro": nombre, "tokens": tokens})
        return resultado

    analisis = data.get("analysis", {}).get("field_types", {}).get("text_es", {})
    return {
        "texto": texto,
        "indexado": _simplificar(analisis.get("index", [])),
        "consulta_con_sinonimos": _simplificar(analisis.get("query", [])),
    }


@app.post("/api/crawler")
def ejecutar_crawler(req: CrawlerRequest) -> dict[str, Any]:
    """Ejecuta el crawler HTML desde la interfaz e indexa los documentos en Solr."""
    docs = crawlear(
        seed_url=req.seed_url,
        max_paginas=req.max_paginas,
        max_profundidad=req.max_profundidad,
    )
    if not docs:
        raise HTTPException(status_code=400, detail="No se pudieron extraer documentos HTML desde la URL semilla.")
    res = indexar_en_solr(docs, solr_url=SOLR_URL)
    return {
        "mensaje": f"Se rastrearon e indexaron {len(docs)} páginas HTML correctamente.",
        "seed_url": req.seed_url,
        "indexados": res["indexados"],
        "muestra_titulos": [d["titulo"] for d in docs[:8]],
    }


@app.post("/api/importar")
async def importar_documento(archivo: UploadFile = File(...)) -> dict[str, Any]:
    if not archivo.filename:
        raise HTTPException(status_code=400, detail="Archivo inválido.")
    contenido = await archivo.read()
    try:
        doc = extraer_archivo(archivo.filename, contenido)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"No se pudo leer el archivo: {exc}") from exc

    indexar_en_solr([doc], solr_url=SOLR_URL)
    return {
        "mensaje": f"Documento '{archivo.filename}' importado e indexado correctamente.",
        "documento": {
            "id": doc["id"],
            "titulo": doc["titulo"],
            "url": doc["url"],
            "tipo_documento": doc["tipo_documento"],
            "categoria": doc["categoria"],
        },
    }


@app.get("/api/archivos/{doc_id}/{nombre}")
def obtener_archivo(doc_id: str, nombre: str, descargar: bool = Query(default=False)) -> FileResponse:
    """Abre o descarga un archivo PDF o DOCX previamente importado."""
    if not doc_id.isalnum():
        raise HTTPException(status_code=400, detail="Identificador inválido.")
    ext = Path(nombre).suffix.lower()
    if ext not in (".pdf", ".docx"):
        raise HTTPException(status_code=400, detail="Formato no permitido.")
    ruta = UPLOADS_DIR / f"{doc_id}{ext}"
    if not ruta.exists():
        raise HTTPException(status_code=404, detail="Archivo no encontrado en el servidor.")

    media_type = (
        "application/pdf"
        if ext == ".pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    if descargar or ext == ".docx":
        return FileResponse(ruta, media_type=media_type, filename=Path(nombre).name)
    return FileResponse(
        ruta,
        media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="{Path(nombre).name}"'},
    )
