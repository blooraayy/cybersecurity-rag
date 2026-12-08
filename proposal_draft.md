# RAG bilingüe de ciberseguridad: registros de vulnerabilidades CVE de INCIBE

## Tema y caso de uso

El proyecto desarrollará un sistema de generación aumentada por recuperación (RAG) para buscar y explicar vulnerabilidades de software y hardware. El usuario podrá hacer preguntas prácticas en español o en inglés, recuperar registros CVE pertinentes y recibir una respuesta breve fundamentada en esos registros y acompañada de citas. Está dirigido a estudiantes, desarrolladores y personal de TI que necesiten comprender una vulnerabilidad. El sistema tendrá una finalidad informativa y no sustituirá los avisos de los fabricantes ni una revisión de seguridad.

## Corpus, fuente y adquisición

El corpus candidato será el conjunto público de vulnerabilidades de INCIBE utilizado en el estudio de Martín-Ruiz et al. (2025), distribuido como un archivo JSON. El volcado local contiene 205.534 CVE únicos; 205.265 tienen descripciones utilizables tanto en inglés como en español. INCIBE-CERT explica que su servicio se basa en información de NVD y la traduce al español.

Para probar recuperación cross-lingual, el corpus experimental no incluirá las dos traducciones de un mismo CVE. Se seleccionarán 50.000 CVE y se conservará una sola descripción por CVE: 25.000 en español y 25.000 en inglés. La asignación será reproducible mediante una semilla fija y se comprobará que ningún `cve_id` aparezca en ambos idiomas. Así se evita que una pregunta en español recupere por casualidad la traducción española del mismo CVE cuando se pretende comprobar si encuentra el documento inglés, y viceversa. El conjunto bilingüe completo contiene suficientes candidatos para esta selección.

La preparación aplicada usa una bolsa candidata de 35.000 documentos por idioma, asignando cada CVE a un solo idioma con una semilla fija y fijando el idioma de los CVE del golden set. El JSON de origen se lee como UTF-8 para conservar correctamente las tildes. Dentro de cada idioma se comparan grupos de cinco palabras normalizadas y se descartan textos con Jaccard ≥ 0,90 frente a un documento ya conservado; los duplicados exactos también se eliminan. En esta ejecución no hubo duplicados exactos; se marcaron 249 casi duplicados en inglés y 126 en español. Después del filtrado quedaron 34.751 candidatos en inglés y 34.874 en español, de los que se seleccionaron 25.000 por idioma. El informe conserva ejemplos de pares marcados para revisión. El umbral puede excluir CVE distintos con descripciones casi idénticas, por lo que se mantiene el volcado original como fuente íntegra.

La unidad documental será una descripción de un CVE en un idioma. La descripción corta completa formará un solo chunk; no se dividirán frases artificialmente. Si una descripción supera el límite de 256 tokens, se dividirá en límites de frase cuando sea posible, con solapamiento pequeño; solo una frase individual demasiado larga se cortará por tokens. El verificador procesó el corpus final completo y contó 51.882 chunks: 25.815 en inglés y 26.067 en español (1,038 chunks por documento). Así se supera el mínimo de 25.000 chunks y cada idioma queda cerca del 50 %.

El muestreo de 50.000 documentos reduce el índice previsto desde los 410.530 documentos que resultarían de indexar ambas traducciones para todos los CVE emparejados. El corpus final genera 51.882 chunks y, por tanto, ese número de embeddings. En la comprobación del corpus final, el modelo procesó 128 chunks a unos 138 chunks por segundo; calcular los 51.882 embeddings tomaría alrededor de 6 minutos. Esta cifra solo cubre el cálculo de embeddings: la lectura, inserción y creación del índice aún no se han medido. Se cronometrará el proceso completo primero con un lote piloto de 1.000 documentos y se extrapolará antes de lanzar la carga completa.

El archivo JSON está estructurado y contiene el texto, por lo que no hace falta extraerlo de páginas web ni de PDF. El corpus experimental filtrado está en `data/processed/corpus_incibe_filtrado.jsonl`; `scripts/prepare_incibe_corpus.py` reproduce su selección y filtrado, y `reports/incibe_corpus_report.json` registra los recuentos y ejemplos de pares descartados. El golden set con preguntas y respuestas esperadas está en `data/sample/golden_set.jsonl`. La muestra preliminar equilibrada de 200 documentos está en `data/sample/muestra_incibe.jsonl`; `scripts/prepare_incibe_sample.py` y `reports/incibe_dataset_report.json` registran sus recuentos.

## Metadatos, licencia y modelo

Cada documento almacenará `cve_id`, `language`, `title`, `source_name` y `source_url`. También se derivará `cve_year` del identificador CVE (por ejemplo, `CVE-2023-...` corresponde a 2023); será un filtro útil pero aproximado, no la fecha exacta de publicación. El JSON no proporciona de forma consistente severidad, fabricante, producto ni fechas exactas como campos separados, así que no se presentarán como metadatos salvo que se incorporen mediante una unión verificada.

Los datos proceden de la lista pública de vulnerabilidades de INCIBE-CERT, basada en información de NVD y traducida al castellano por INCIBE. La página consultada no especifica una licencia de reutilización para el listado. El proyecto registrará la fuente y la fecha de descarga, citará a INCIBE y a NVD, respetará las condiciones de uso y no redistribuirá el corpus; su uso será académico.

El modelo de embeddings elegido es `intfloat/multilingual-e5-base`. Su ficha oficial indica licencia MIT, vectores de 768 dimensiones y un máximo de 512 tokens; para recuperación requiere los prefijos `query: ` y `passage: `. El verificador local pudo cargar el modelo y confirmó esos límites.

## Preguntas de ejemplo y evaluación

El golden set tendrá preguntas en español e inglés. Para cada pregunta se registrará el conjunto de CVE relevantes esperado y el idioma del documento fuente. En la parte cross-lingual, la pregunta estará en un idioma y todos los documentos relevantes estarán en el otro; se comprobará además que no exista en el corpus otra versión del mismo CVE en el idioma de la pregunta. Así, una buena recuperación sí requiere cruzar idiomas. Las asignaciones de los CVE usados en estas preguntas se fijarán al construir el corpus, sin duplicar su documento en el otro idioma.

1. **Español, consulta factual:** ¿Qué información puede divulgarse en CVE-2022-20104 y qué condición de acceso describe el registro? **Respuesta esperada:** información local por control de acceso inapropiado, sin privilegios de ejecución adicionales ni interacción del usuario.
2. **Inglés, consulta factual:** How can CVE-2006-3952 be exploited, according to the record? **Expected answer:** a long argument to the PASS command can enable remote arbitrary-code execution.
3. **Español, con filtros `language = es`, `cve_year = 2023`:** ¿Qué tipo de vulnerabilidad afecta al firmware ioLogik E1200 v3.3 y anteriores, y qué podría hacer un atacante? **CVEs esperados:** `CVE-2023-5961`.
4. **Inglés, con filtros `language = en`, `cve_year = 2022`:** Which command injection affects D-Link DIR-816 firmware A2_v1.10CNB04 through `/goform/setSysAdm`, and which parameters are involved? **Expected CVE:** `CVE-2022-28915`; parameters `admuser` and `admpass`.
5. **Cross-lingual español → inglés:** ¿Qué parámetro del router IP-COM M50 puede desencadenar una inyección de comandos? **Documento relevante único:** `CVE-2022-45711` en inglés; parámetro `hostname` de `formSetNetCheckTools`.
6. **Cross-lingual inglés → español:** What object is deleted when a crafted Office document exploits the use-after-free flaw in `MCPlayer.dll` in Microsoft Windows Media Center? **Documento relevante único:** `CVE-2014-4060` en español; objeto `CSyncBasePlayer`.

Las seis preguntas y sus respuestas esperadas están en `golden_set.jsonl`. Las preguntas con filtros tienen cada una un único CVE esperado. Los dos casos cross-lingual tienen la traducción del CVE objetivo excluida del índice y se reportarán por separado de las consultas monolingües.

## Referencias

- INCIBE-CERT. *Vulnerabilidades*. https://www.incibe.es/incibe-cert/alerta-temprana/vulnerabilidades
- Martín-Ruiz, M. L. et al. (2025). *Generative Artificial Intelligence and Machine Translators in Spanish Translation of Early Vulnerability Cybersecurity Alerts*. Applied Sciences, 15(8), 4090. https://doi.org/10.3390/app15084090
- National Vulnerability Database. *Data Feeds*. https://nvd.nist.gov/vuln/data-feeds
- intfloat. *Ficha del modelo multilingual-e5-base*. https://huggingface.co/intfloat/multilingual-e5-base

## Salida completa de `check_project.py`

```text
======================================================================
check_project.py - project proposal check
======================================================================
Sample:          data/processed/corpus_incibe_filtrado.jsonl
Model:           intfloat/multilingual-e5-base
Total documents: 50,000 (your estimate for the full corpus)
Query prefix:    "query: "
Passage prefix:  "passage: "
Loading weights: 100%|████████████████████████████████████████████████████████████████████████████████████████████████████████████████████████████████████| 199/199 [00:00<00:00, 869.40it/s]
Python 3.12.7 | sentence-transformers 6.1.0 | torch 2.11.0+cu128 | Windows AMD64

1. MODEL
   Device:             cuda:0
   Dimension:          768
   max_seq_length:     512
   Tokens taken by the passage prefix and special tokens: 4 -> 252 text tokens per 256-token chunk

2. SAMPLE (50000 documents)
   language      docs       words      tokens    chunks  % chunks
   en           25000   1,106,310   2,120,069    25,815     49.8%
   es           25000   1,453,033   2,664,528    26,067     50.2%
   Words per full 256-token chunk: 135 (the last chunk of each document is usually shorter)

3. FULL CORPUS (estimate)
   Chunks per document (sample average): 1.0
   Estimated 256-token chunks: 51,882

4. SPEED (encoding 128 chunks of your sample; please wait)
   128 chunks in 0.9 s -> 138.2 chunks/s
   Estimated time for the full corpus: 0 h 6 min (embeddings only; reading, chunking and inserting not included)

5. REQUIREMENTS (brief, Part 1)
   [OK] Dimension 768 <= 1024 (section 4.1)
   [OK] max_seq_length 512 >= 512 (section 4.1)
   [OK] Languages in the sample: 2 >= 2 (section 3)
   [OK] Language 'en': 49.8 % of chunks >= 20 % (section 3)
   [OK] Language 'es': 50.2 % of chunks >= 20 % (section 3)
   [OK] Documents: 50,000 >= 1,000 (section 2.1)
   [OK] Chunks: 51,882 >= 25,000 (section 2.1; recommended ~50,000)
   [OK] Documents in the sample: 50000 >= 50 (sample reliability)

Remember: these are estimates from a sample. Copy this whole output into your proposal.
```
