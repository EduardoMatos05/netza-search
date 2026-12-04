"""
Crawler HTML en español e indexador para Apache Solr.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

SOLR_URL_DEFAULT = "http://localhost:8983/solr/briw"
SEED_DEFAULT = "https://es.wikipedia.org/wiki/Inteligencia_artificial"
USER_AGENT = "Netza-Search/1.0"

WIKI_SKIP_PREFIXES = (
    "/wiki/Especial:",
    "/wiki/Wikipedia:",
    "/wiki/Ayuda:",
    "/wiki/Archivo:",
    "/wiki/Plantilla:",
    "/wiki/Categoría:",
    "/wiki/Categoria:",
    "/wiki/Portal:",
    "/wiki/Anexo:",
    "/wiki/Discusión:",
    "/wiki/Usuario:",
    "/wiki/Wikiproyecto:",
    "/wiki/Módulo:",
    "/wiki/MediaWiki:",
)

BINARY_EXTENSIONS = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".webp",
    ".mp3", ".mp4", ".zip", ".rar", ".tar", ".gz", ".exe", ".css", ".js",
)

IGNORED_PATH_SEGMENTS = {
    "es", "en", "mx", "wiki", "index", "index.html", "index.php", "home",
    "p", "page", "pages", "post", "posts", "articulo", "articulos", "blog",
}


def extraer_categorias_dinamicas(url: str, soup: BeautifulSoup, es_wiki: bool) -> tuple[str, list[str]]:
    """Extrae categoría principal y etiquetas de forma dinámica desde el HTML o la URL."""
    etiquetas: list[str] = []

    if es_wiki:
        for a in soup.select("#mw-normal-catlinks ul li a"):
            cat = a.get_text(" ", strip=True)
            if (
                cat
                and len(cat) <= 60
                and not cat.startswith(("Wikipedia:", "Artículos", "Páginas"))
            ):
                etiquetas.append(cat)
        etiquetas = etiquetas[:6]
        principal = etiquetas[0] if etiquetas else "Enciclopedia"
        return principal, etiquetas or [principal]

    # 1. Metadatos estándar de sección/categoría
    principal = ""
    for selector in (
        'meta[property="article:section"]',
        'meta[name="section"]',
        'meta[name="category"]',
    ):
        tag = soup.select_one(selector)
        if tag and tag.get("content", "").strip():
            principal = tag["content"].strip()[:60]
            break

    # 2. Palabras clave en <meta name="keywords">
    kw_tag = soup.select_one('meta[name="keywords"]')
    if kw_tag and kw_tag.get("content"):
        for raw in kw_tag["content"].split(","):
            limpia = raw.strip()
            if 2 <= len(limpia) <= 50 and limpia not in etiquetas:
                etiquetas.append(limpia)
        etiquetas = etiquetas[:6]

    # 3. Primer segmento útil de la ruta URL (ej. /deportes/futbol -> Deportes)
    if not principal:
        segmentos = [unquote(s) for s in urlparse(url).path.split("/") if s]
        for seg in segmentos:
            seg_limpio = re.sub(r"\.[a-z0-9]+$", "", seg, flags=re.IGNORECASE)
            if (
                len(seg_limpio) >= 3
                and not seg_limpio.isdigit()
                and seg_limpio.lower() not in IGNORED_PATH_SEGMENTS
            ):
                principal = seg_limpio.replace("-", " ").replace("_", " ").strip().capitalize()[:60]
                break

    if not principal:
        principal = etiquetas[0] if etiquetas else "General"
    if principal not in etiquetas:
        etiquetas = [principal, *etiquetas][:6]

    return principal, etiquetas


def _parsear_anio(valor: str) -> int | None:
    match = re.search(r"\b(19\d{2}|20\d{2})\b", valor)
    if not match:
        return None
    anio = int(match.group(1))
    anio_actual = datetime.now(timezone.utc).year
    return anio if 1900 <= anio <= anio_actual + 1 else None


def extraer_anio_publicacion(soup: BeautifulSoup, es_wiki: bool, anio_fallback: int) -> int:
    # 1. Metadatos HTML estándar
    for selector in (
        'meta[property="article:published_time"]',
        'meta[name="pubdate"]',
        'meta[name="publish-date"]',
        'meta[name="date"]',
        'meta[name="DC.date.issued"]',
        'meta[property="og:updated_time"]',
    ):
        tag = soup.select_one(selector)
        if tag and tag.get("content"):
            anio = _parsear_anio(tag["content"])
            if anio:
                return anio

    # 2. JSON-LD (datePublished / dateModified)
    for script in soup.select('script[type="application/ld+json"]'):
        contenido = script.string or ""
        for clave in ("datePublished", "dateCreated", "dateModified"):
            m = re.search(rf'"{clave}"\s*:\s*"([^"]+)"', contenido)
            if m:
                anio = _parsear_anio(m.group(1))
                if anio:
                    return anio

    # 3. Etiqueta <time datetime="...">
    for time_tag in soup.select("time[datetime]"):
        anio = _parsear_anio(time_tag.get("datetime", ""))
        if anio:
            return anio

    # 4. Última edición en Wikipedia
    if es_wiki:
        lastmod = soup.select_one("#footer-info-lastmod")
        if lastmod:
            anio = _parsear_anio(lastmod.get_text(" ", strip=True))
            if anio:
                return anio

    return anio_fallback


def normalizar_url(url: str) -> str:
    parsed = urlparse(url)
    clean = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    if clean.endswith("/") and len(parsed.path) > 1:
        clean = clean[:-1]
    return clean


def es_url_valida(url: str, dominio_objetivo: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return False
    if parsed.netloc != dominio_objetivo:
        return False
    path_lower = parsed.path.lower()
    if any(path_lower.endswith(ext) for ext in BINARY_EXTENSIONS):
        return False
    if "wikipedia.org" in dominio_objetivo:
        decoded_path = unquote(parsed.path)
        if not decoded_path.startswith("/wiki/"):
            return False
        if any(decoded_path.startswith(pref) for pref in WIKI_SKIP_PREFIXES):
            return False
        if ":" in decoded_path[len("/wiki/"):]:
            return False
    return True


def extraer_documento(url: str, html: str, profundidad: int) -> tuple[dict[str, Any] | None, list[str]]:
    soup = BeautifulSoup(html, "html.parser")
    parsed = urlparse(url)
    dominio = parsed.netloc
    es_wiki = "wikipedia.org" in dominio

    # Recolectar enlaces antes de limpiar el DOM
    enlaces: list[str] = []
    contenedor_enlaces = soup.select_one("#mw-content-text .mw-parser-output") if es_wiki else soup
    if contenedor_enlaces:
        for a in contenedor_enlaces.find_all("a", href=True):
            href = a["href"].strip()
            if not href or href.startswith("#") or href.startswith("javascript:") or href.startswith("mailto:"):
                continue
            absoluta = normalizar_url(urljoin(url, href))
            if es_url_valida(absoluta, dominio):
                enlaces.append(absoluta)

    # Extraer categoría principal y etiquetas de forma dinámica
    categoria, categorias_extraidas = extraer_categorias_dinamicas(url, soup, es_wiki)

    # Extraer título
    titulo = ""
    if es_wiki:
        h1 = soup.select_one("#firstHeading")
        if h1:
            titulo = h1.get_text(" ", strip=True)
    if not titulo and soup.title and soup.title.string:
        titulo = soup.title.string.strip()
        titulo = re.sub(r"\s*[-–|]\s*Wikipedia.*$", "", titulo, flags=re.IGNORECASE)
    if not titulo:
        h1 = soup.find("h1")
        titulo = h1.get_text(" ", strip=True) if h1 else url

    # Extraer contenido principal limpio
    if es_wiki:
        cuerpo = soup.select_one("#mw-content-text .mw-parser-output")
    else:
        cuerpo = soup.find("article") or soup.find("main") or soup.body

    if not cuerpo:
        return None, enlaces

    for selector in (
        "script", "style", "noscript", "nav", "footer", "header",
        "table", ".infobox", ".navbox", ".reflist", ".mw-editsection",
        "sup.reference", ".toc", ".hatnote", ".mbox-small", ".ambox",
    ):
        for tag in cuerpo.select(selector):
            tag.decompose()

    parrafos = [
        re.sub(r"\s+", " ", p.get_text(" ", strip=True))
        for p in cuerpo.find_all("p")
    ]
    parrafos = [p for p in parrafos if len(p) >= 40]

    if not parrafos:
        texto_plano = re.sub(r"\s+", " ", cuerpo.get_text(" ", strip=True))
        if len(texto_plano) < 100:
            return None, enlaces
        resumen = texto_plano[:350]
        contenido = texto_plano[:15000]
    else:
        resumen = parrafos[0][:400]
        contenido = "\n".join(parrafos)[:15000]

    ahora = datetime.now(timezone.utc)
    anio_publicacion = extraer_anio_publicacion(soup, es_wiki, ahora.year)

    doc_id = hashlib.md5(url.encode("utf-8")).hexdigest()
    doc = {
        "id": doc_id,
        "url": url,
        "titulo": titulo,
        "resumen": resumen,
        "contenido": contenido,
        "dominio": dominio,
        "categoria": categoria,
        "categorias": categorias_extraidas,
        "tipo_documento": "HTML",
        "idioma": "es",
        "anio": anio_publicacion,
        "profundidad": profundidad,
        "fecha_indexado": ahora.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return doc, enlaces


def cargar_robots_txt(sesion: requests.Session, seed_url: str) -> RobotFileParser | None:
    parsed = urlparse(seed_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    try:
        resp = sesion.get(robots_url, timeout=6)
        if resp.status_code == 200:
            rp.parse(resp.text.splitlines())
            return rp
    except requests.RequestException:
        pass
    return None


def crawlear(
    seed_url: str = SEED_DEFAULT,
    max_paginas: int = 40,
    max_profundidad: int = 2,
    pausa: float = 0.25,
) -> list[dict[str, Any]]:
    seed_url = normalizar_url(seed_url)
    dominio = urlparse(seed_url).netloc
    cola: deque[tuple[str, int]] = deque([(seed_url, 0)])
    visitadas: set[str] = set()
    documentos: list[dict[str, Any]] = []

    sesion = requests.Session()
    sesion.headers.update({
        "User-Agent": USER_AGENT,
        "Accept-Language": "es-MX,es;q=0.9",
    })
    robots = cargar_robots_txt(sesion, seed_url)

    while cola and len(documentos) < max_paginas:
        url, prof = cola.popleft()
        if url in visitadas or prof > max_profundidad:
            continue
        visitadas.add(url)

        if robots is not None and not robots.can_fetch(USER_AGENT, url):
            continue

        try:
            resp = sesion.get(url, timeout=12)
            if resp.status_code != 200:
                continue
            ctype = resp.headers.get("Content-Type", "").lower()
            if "text/html" not in ctype:
                continue
            resp.encoding = resp.apparent_encoding or "utf-8"
        except requests.RequestException:
            continue

        doc, enlaces = extraer_documento(url, resp.text, prof)
        if doc:
            documentos.append(doc)
            print(f"[{len(documentos)}/{max_paginas}] (prof={prof}) {doc['titulo']} -> {doc['categoria']}")

        if prof < max_profundidad:
            for sig in enlaces:
                if sig not in visitadas and urlparse(sig).netloc == dominio:
                    cola.append((sig, prof + 1))

        if pausa > 0:
            time.sleep(pausa)

    return documentos


def indexar_en_solr(documentos: list[dict[str, Any]], solr_url: str = SOLR_URL_DEFAULT) -> dict[str, Any]:
    if not documentos:
        return {"indexados": 0}
    resp = requests.post(
        f"{solr_url}/update",
        params={"commit": "true"},
        json=documentos,
        timeout=30,
    )
    resp.raise_for_status()

    # Reconstruir el índice de autocompletado (SuggestComponent)
    requests.get(
        f"{solr_url}/suggest",
        params={"suggest.build": "true", "wt": "json"},
        timeout=20,
    )
    return {"indexados": len(documentos), "solr_status": resp.json().get("responseHeader", {}).get("status", 0)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Crawler HTML en español e indexador para Apache Solr")
    parser.add_argument("--seed", default=SEED_DEFAULT, help="URL semilla inicial")
    parser.add_argument("--max-pages", type=int, default=40, help="Número máximo de páginas a indexar")
    parser.add_argument("--max-depth", type=int, default=2, help="Profundidad máxima de crawling")
    parser.add_argument("--solr", default=SOLR_URL_DEFAULT, help="URL base del core de Solr")
    parser.add_argument("--output", default="data/corpus_crawleado.json", help="Archivo JSON de respaldo")
    parser.add_argument("--skip-index", action="store_true", help="Solo guardar JSON sin enviar a Solr")
    args = parser.parse_args()

    print(f"Iniciando crawling desde: {args.seed} (max={args.max_pages}, prof={args.max_depth})")
    docs = crawlear(args.seed, max_paginas=args.max_pages, max_profundidad=args.max_depth)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(docs, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Respaldo guardado en: {out_path} ({len(docs)} documentos)")

    if not args.skip_index and docs:
        res = indexar_en_solr(docs, solr_url=args.solr)
        print(f"Indexación en Solr completada: {res}")


if __name__ == "__main__":
    main()
