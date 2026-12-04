# Netza-Search

Buscador en español que rastrea páginas web e importa documentos PDF/DOCX, los indexa en **Apache Solr** y permite consultarlos con búsqueda booleana, relevancia ponderada, autocompletado, corrección ortográfica, facetas, snippets y sinonimia.

Proyecto de la asignatura **Búsqueda y Recuperación de Información en la Web** — Dr. Víctor Hugo Menéndez Domínguez.

---

## Ejecutar en cualquier computadora (recomendado)

Solo necesitas **[Docker Desktop](https://www.docker.com/products/docker-desktop/)** abierto y funcionando. No hace falta instalar Python, Java ni Solr.

```bash
git clone https://github.com/EduardoMatos05/netza-search.git
cd netza-search
docker compose up -d --build
```

Espera **1 o 2 minutos** la primera vez: se descargan las imágenes, arranca Solr y se carga el índice automáticamente (páginas de Wikipedia rastreadas de antemano + 2 documentos de ejemplo PDF y DOCX).

| Qué | Dónde |
|---|---|
| Buscador | <http://localhost:8000> |
| Panel de Solr | <http://localhost:8983/solr/#/briw> |

Para ver el avance de la carga: `docker compose logs -f app` (termina con `[carga] Listo: … documentos en el índice` y `Uvicorn running`).

### Comandos útiles

| Acción | Comando |
|---|---|
| Detener | `docker compose down` |
| Volver a arrancar | `docker compose up -d` |
| Borrar el índice y empezar de cero | `docker compose down -v` y luego `docker compose up -d --build` |
| Volver a cargar el corpus sin borrar nada | `docker compose exec app python scripts/cargar_datos.py --forzar` |

> Si los puertos **8000** u **8983** ya están ocupados (por ejemplo, por otro Solr), detén ese programa antes de ejecutar `docker compose up`.

---

## Ejecutar sin Docker (manual)

Requiere **Python 3.10+** y **Java 11+**.

1. Descarga [Solr 9.7](https://archive.apache.org/dist/solr/solr/9.7.0/solr-9.7.0.tgz), descomprímelo y crea el core con la configuración del proyecto:
   ```bash
   cp -r solr/configsets/briw_es solr-9.7.0/server/solr/configsets/
   solr-9.7.0/bin/solr start -p 8983
   solr-9.7.0/bin/solr create -c briw -d briw_es
   ```
2. Instala dependencias y carga el índice:
   ```bash
   python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
   pip install -r requirements.txt
   python scripts/cargar_datos.py
   ```
3. Inicia el buscador:
   ```bash
   uvicorn app.main:app --port 8000
   ```

---

## Funcionalidades

- **Rastreo web (crawling HTML):** desde una URL semilla, con control de profundidad, limpieza del HTML y extracción de categorías y año. Se usa desde **Herramientas → Rastreo web** o con `python crawler/crawler.py --seed URL --max-pages 35 --max-depth 2`.
- **Preprocesamiento en español:** tokenización, minúsculas, normalización de acentos (`ASCIIFoldingFilter`), *stopwords* y *stemming* (`SpanishLightStemFilter`).
- **Sinonimia:** diccionario propio en español con `SynonymGraphFilter` (`ordenador` = `computadora`).
- **Búsqueda booleana y por frases:** `AND`, `OR`, `NOT`, paréntesis y frases exactas con `eDisMax`.
- **Relevancia ponderada:** pesos por campo (`qf`: título, resumen, contenido) y por término (`cerebro^5`).
- **Autocompletado:** `SuggestComponent` y prefijos del índice, navegable con teclado.
- **Corrección ortográfica:** “¿Quizás quisiste decir…?” con `SpellCheckComponent`.
- **Facetas y filtros:** categoría, formato, fuente y año (exacto o rango).
- **Ordenamiento:** por relevancia, más recientes o más antiguos.
- **Snippets resaltados:** con *Unified Highlighter*.
- **Importación de documentos:** PDF y DOCX, con descarga del original.
- **Inspector de análisis:** muestra cada filtro que aplica Solr al texto.
- **Servicio REST (JSON) y XML:** `/api/buscar`, `/api/sugerencias`, `/api/analizar`, `/api/crawler`, `/api/importar`; XML directo de Solr con `wt=xml`.

Documentación en PDF:
- [Guía de ensayo](docs/Guia_de_ensayo_Netza-Search.pdf): cómo mostrar paso a paso cada punto de la lista de cotejo.
- [Glosario](docs/Glosario_Netza-Search.pdf): qué es cada término y tecnología.

## Estructura

```
app/            Backend FastAPI e interfaz web (static/)
crawler/        Crawler HTML e importador de PDF/DOCX
scripts/        cargar_datos.py: carga inicial del índice
solr/           Configuración del core (esquema, sinónimos, stopwords)
data/           Corpus rastreado y documentos de ejemplo
docs/           Guía de ensayo y glosario en PDF
```

## Integrantes

| Integrante | GitHub |
| :--- | :--- |
| Chan Torres, Giuseph Alexis | [@Giuseph-CT](https://github.com/Giuseph-CT) |
| Matos Uc, Eduardo José | [@EduardoMatos05](https://github.com/EduardoMatos05) |
| Novelo Góngora, Aldrin Enrique | [@Aldrin1710](https://github.com/Aldrin1710) |
| Vega Nolasco, Erick Ricardo | [@printerick3](https://github.com/printerick3) |

Repositorio original del equipo: [Aldrin1710/BRIW-2026](https://github.com/Aldrin1710/BRIW-2026).
