"""
Importador de documentos PDF y Word (.docx) a Apache Solr.
Permite extraer texto limpio de archivos locales e indexarlos en el mismo core.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import docx
from pypdf import PdfReader

from crawler import SOLR_URL_DEFAULT, indexar_en_solr

UPLOADS_DIR = Path(__file__).resolve().parent.parent / "data" / "uploads"


def _construir_doc(
    nombre_archivo: str,
    titulo: str,
    texto: str,
    tipo: str,
    contenido_bytes: bytes | None = None,
    anio: int | None = None,
) -> dict[str, Any]:
    ahora = datetime.now(timezone.utc)
    resumen = texto[:400] if texto else titulo
    categoria = f"Documento {tipo}"
    nombre_limpio = Path(nombre_archivo).name
    doc_id = hashlib.md5(f"local://{tipo}/{nombre_limpio}".encode("utf-8")).hexdigest()

    if contenido_bytes is not None:
        UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        ext = Path(nombre_limpio).suffix.lower()
        (UPLOADS_DIR / f"{doc_id}{ext}").write_bytes(contenido_bytes)

    return {
        "id": doc_id,
        "url": f"/api/archivos/{doc_id}/{quote(nombre_limpio)}",
        "titulo": titulo,
        "resumen": resumen,
        "contenido": texto[:20000],
        "dominio": "documentos.locales",
        "categoria": categoria,
        "categorias": [categoria, f"Documento {tipo}"],
        "tipo_documento": tipo,
        "idioma": "es",
        "anio": anio or ahora.year,
        "profundidad": 0,
        "fecha_indexado": ahora.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def extraer_pdf(contenido_bytes: bytes, nombre_archivo: str) -> dict[str, Any]:
    lector = PdfReader(io.BytesIO(contenido_bytes))
    paginas = [p.extract_text() or "" for p in lector.pages]
    texto = re.sub(r"\s+", " ", " ".join(paginas)).strip()
    titulo = Path(nombre_archivo).stem.replace("_", " ").replace("-", " ").strip()
    anio = None
    if lector.metadata:
        fecha = lector.metadata.creation_date or lector.metadata.modification_date
        if fecha:
            anio = fecha.year
    return _construir_doc(nombre_archivo, titulo, texto, "PDF", contenido_bytes, anio=anio)


def extraer_docx(contenido_bytes: bytes, nombre_archivo: str) -> dict[str, Any]:
    documento = docx.Document(io.BytesIO(contenido_bytes))
    parrafos = [p.text.strip() for p in documento.paragraphs if p.text.strip()]
    texto = "\n".join(parrafos)
    titulo = parrafos[0][:120] if parrafos else Path(nombre_archivo).stem
    fecha = documento.core_properties.created or documento.core_properties.modified
    anio = fecha.year if fecha else None
    return _construir_doc(nombre_archivo, titulo, texto, "DOCX", contenido_bytes, anio=anio)


def extraer_archivo(nombre_archivo: str, contenido_bytes: bytes) -> dict[str, Any]:
    ext = Path(nombre_archivo).suffix.lower()
    if ext == ".pdf":
        return extraer_pdf(contenido_bytes, nombre_archivo)
    if ext == ".docx":
        return extraer_docx(contenido_bytes, nombre_archivo)
    raise ValueError("Solo se soportan archivos .pdf y .docx")


def main() -> None:
    parser = argparse.ArgumentParser(description="Importa archivos PDF y DOCX a Apache Solr")
    parser.add_argument("archivos", nargs="+", help="Rutas a archivos .pdf o .docx")
    parser.add_argument("--solr", default=SOLR_URL_DEFAULT, help="URL del core de Solr")
    args = parser.parse_args()

    docs = []
    for ruta_str in args.archivos:
        ruta = Path(ruta_str)
        if not ruta.exists():
            print(f"No existe: {ruta}")
            continue
        doc = extraer_archivo(ruta.name, ruta.read_bytes())
        docs.append(doc)
        print(f"Procesado: {ruta.name} ({doc['tipo_documento']}, {len(doc['contenido'])} caracteres)")

    if docs:
        res = indexar_en_solr(docs, solr_url=args.solr)
        print(f"Indexados en Solr: {res}")


if __name__ == "__main__":
    main()
