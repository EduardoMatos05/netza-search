"""
Carga inicial del índice de Netza-Search.

Espera a que Solr esté disponible y, si el core está vacío, indexa:
  - el corpus rastreado de antemano (data/corpus_crawleado.json)
  - los documentos de ejemplo PDF/DOCX (data/documentos_demo/)

Así el buscador funciona desde el primer arranque, sin rastrear nada.

Uso:
    python scripts/cargar_datos.py            # solo carga si el índice está vacío
    python scripts/cargar_datos.py --forzar   # vuelve a indexar aunque ya haya datos
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "crawler"))

from crawler import SOLR_URL_DEFAULT, indexar_en_solr  # noqa: E402
from importar_docs import extraer_archivo  # noqa: E402

CORPUS = BASE_DIR / "data" / "corpus_crawleado.json"
DOCS_DEMO = BASE_DIR / "data" / "documentos_demo"


def esperar_solr(solr_url: str, timeout: int) -> int:
    """Espera a que el core responda y devuelve cuántos documentos tiene."""
    limite = time.time() + timeout
    while True:
        try:
            resp = requests.get(f"{solr_url}/select", params={"q": "*:*", "rows": 0, "wt": "json"}, timeout=5)
            if resp.status_code == 200:
                return int(resp.json()["response"]["numFound"])
        except (requests.RequestException, ValueError, KeyError):
            pass
        if time.time() > limite:
            raise SystemExit(f"[carga] Solr no respondió en {timeout} s ({solr_url}).")
        print("[carga] Esperando a Solr...", flush=True)
        time.sleep(3)


def main() -> None:
    parser = argparse.ArgumentParser(description="Carga inicial del índice de Netza-Search")
    parser.add_argument("--solr", default=os.getenv("SOLR_URL", SOLR_URL_DEFAULT), help="URL del core de Solr")
    parser.add_argument("--forzar", action="store_true", help="Indexar aunque el índice ya tenga documentos")
    parser.add_argument("--timeout", type=int, default=180, help="Segundos máximos de espera a Solr")
    args = parser.parse_args()

    total = esperar_solr(args.solr, args.timeout)
    if total > 0 and not args.forzar:
        print(f"[carga] El índice ya tiene {total} documentos; no se vuelve a cargar.", flush=True)
        return

    documentos = json.loads(CORPUS.read_text(encoding="utf-8"))
    print(f"[carga] Corpus web: {len(documentos)} páginas.", flush=True)

    for archivo in sorted(DOCS_DEMO.glob("*")):
        if archivo.suffix.lower() in {".pdf", ".docx"}:
            documentos.append(extraer_archivo(archivo.name, archivo.read_bytes()))
            print(f"[carga] Documento local: {archivo.name}", flush=True)

    res = indexar_en_solr(documentos, solr_url=args.solr)
    total = esperar_solr(args.solr, args.timeout)
    print(f"[carga] Listo: {res['indexados']} documentos enviados, {total} en el índice.", flush=True)


if __name__ == "__main__":
    main()
