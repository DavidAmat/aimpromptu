# 09-ocr-fast: prompt

Written on 2026-12-14 from the user's message at the end of implementation 08 (the user's words in Spanish, then the starting point for
the agents). The plan is [`09-plan.md`](09-plan.md).

## 1. La petición del usuario (2026-12-14)

Movemos todo lo relacionado con mejorar la rapidez del OCR a una implementación nueva, la #9.

- **Rapidez.** Hay mil maneras de hacer más eficientes las redes: optimizarlas, quizá perdiendo un poco de calidad, para que vayan
  muchísimo más rápido. Si los cambios en la lectura son muy mínimos y los errores poco críticos o muy pocos, se puede aceptar, si con
  ello el coste de 1 página baja dramáticamente a 2-3 segundos como máximo. La idea es que un PDF grande, de unas 150 páginas, se lea
  en 5 minutos o menos.
- **Astra.** Se puede usar Astra 6.3 (suscripción de ChatGPT, ver `context/guidelines/guideline-my-ai-subscriptions.md`) para consultas
  puntuales de su opinión, o cuando haya que hacer tareas de mejora de rapidez y eficiencia. Consultar con Astra maneras de hacer esto
  más eficiente: quizá algunas redes se pueden cuantizar; quizá hay frameworks para servir estas redes (Torch, Torch Compile u otros)
  que sean eficientes tanto en GPU como en CPU, más rápidos, y que paralelicemos más.
- **La máquina.** Ubuntu con 64 GB de RAM, más de 30 cores y una GPU de 24 GB: muchos recursos que podemos explotar. Podemos ver cuánto
  estrés aguanta la máquina para que la ingestión de los PDFs sea eficiente.
- **Ser más inteligentes con el texto.** Empezar a usar modelos de OCR de texto para detectar, dentro de un PDF muy grande de muchas
  páginas, cuándo empieza una obra nueva: un título, un subtítulo o un número antes de la primera línea; o cuando una obra termina y hay
  mucho espacio en blanco o varias líneas en blanco; o las dos líneas finales, y la partitura siguiente empieza con un número grande o
  con "Op. XX No. XX". Hay muchísimas señales en el texto para sacar primero un **esqueleto de las obras** del PDF, y así repartir las
  obras de un mismo PDF entre varios workers. Cada página o rango de páginas será una composición distinta con su propio título (por
  ejemplo, inventado: "Chopin - Op. 32 No. 2 - Nocturno 18"), poniendo solo la información que se ve en la partitura. A veces la
  información viene también del nombre del fichero (`nocturne-op32-no2.pdf`). Cómo sacar esta información debe ser también un foco
  de este plan.
- **El objetivo final.** Una vez optimizado todo, elegir unos cuantos PDFs de nuestra base de datos (las partituras de Chopin y de todos
  los compositores), ingerirlos y generar las partituras y, como un árbol, las obras de cada artista en la aplicación: una primera
  sección de música clásica con los artistas y todas sus obras bien catalogadas. Por ejemplo, en Chopin una carpeta para Mazurcas, otra
  para Polonesas, Nocturnos, Valses, Conciertos, Variaciones, etc.
- **Cómo se trabaja.** Todo orchestrator usa `context/guidelines/`: el estilo de comunicación (con el usuario), mis suscripciones de IA,
  la guideline del orchestrator, la de parallel agents (cada orchestrator lanza subagents dentro de su misma sesión) y la de
  implementation plans: un único plan de implementación; cada fase es 1 sesión donde un orchestrator lanza varios parallel agents o usa
  la suscripción de OpenCode para lanzar los coding agents de DeepSeek, que son más baratos.

## 2. Starting point (for the agents)

**The reader in the app (implementation 08, done and merged into `master` on 2026-12-13).**
- Scene-9 of 08 Phase 3B reads a PDF page: the segmenter (classical CV: page -> staffs -> líneas), each línea cut at 24 px per staff
  space, the base read with about 10 small PyTorch detectors (grupos as an ensemble of 3 nets at 2 scales, silencios 3 nets, claves 2,
  octavas, alteraciones, figuras 3 parts, puntillos with digits and numclf, adornos, otros 3 runs + alt), then the fixes of scenes 6 to 9
  (staffs completion with a re-read, zoom tiles, adorno zoom, heads, frame, signs, small notes), a text reader and the second pass.
- Code: the app's copy `aitu-backend/src/aitu_backend/ocr/` is generated from the lab (`aitu-backend/ocr/lab/granular/`,
  `aitu-backend/ocr/aitu_ocr/`) by `aitu-backend/ocr/lab/export_app.py`; a test checks the copy equals the lab and that a reading opens
  no lab file. The PDF job: `aitu-backend/src/aitu_backend/pdf_piece/` (one child process per job, líneas read one after another).
- Weights: 22 files, 137 MB, in `<AITU_OMR_MODELS>/ocr08/det/` (host `/mnt/ssd2/aimpromptu/home/omr/ocr08`).
- Notes: `context/implementations/08-ocr-best/08-implementation-phase-5.md` section 6; docs
  `documentation/services/backend/pdf-reader.md`.

**Speed today.**
- GPU (RTX 4090): about 30 s a page (5 to 6 líneas a page). Op. 2 p9-11 92 s, Nocturne Op. 9/2 p1-2 46 s, Schubert p6-7 36 s.
- CPU: about 20 to 40 s a línea. Base read of one línea on the CPU (no fixes): grupos_net 4-6 s, grupos_big_net 7-11 s, silencios
  1.3-1.9, claves 1.4-2.0, alteraciones 1.4-2.0, otros 1.5-2.0, puntillos 1.0-1.5, octavas 0.5-0.8, figuras and adornos 0.2-0.3.
- Earlier records: 08 task 3B.3.1.3 reached 1.21 s a línea on the GPU (pages in parallel, one shared grupos read) with a shorter chain;
  08 task 3.1.4.6 measured 0.87 s a page on the GPU for an older network path. The plan's target of 2 s a page (08 task 4.7) was not
  met: the fixes of scenes 6 to 9 and the app's sequential child brought it to about 5 s a línea.

**Accuracy to keep.** Scene-9's critical errors on the 08 benchmark sets (08 `08-implementation-phase-3B.4.md` section 9.3, format
4.1 rules of G7): gval 20, gtrain 140, pdev 22.

**The corpus.** `/mnt/ssd2/aimpromptu/ocr/partituras/<Composer>/`: 272 PDFs, 8 167 pages (Chopin 235 files and 2 736 pages, many already
one work a file, in genre folders; Beethoven 1 353 pages in 5 files; Schubert 1 054; Schumann 880; Mozart 580; Debussy 463 in 1 file;
Liszt 387; Rachmaninoff 368; Brahms 346). Almost none has a text layer (2 of a sample of 40), so titles need a text OCR.

**The machine.** Ubuntu, i9 with 32 cores (it heats fast: CPU jobs on cores 16-31, about 88 C at most), 62 GB RAM, RTX 4090 24 GB. The
GPU is shared: the knowledge base (KB) pauses through `kb-compute` claims, the app's backend holds about 11 GB for the transcription
model, and other projects (for example `muscriptor_remote.py` of aitu-research) take it at times. torch 2.13 + CUDA 13, onnxruntime
installed; no TensorRT, OpenVINO or text OCR installed.

**Models.** GPT-6.3 Astra runs only in the ChatGPT app (Codex answers "not supported when using Codex with a ChatGPT account",
2026-12-14); GPT-6.2 Astra, Sol and Terra run through `codex exec`. A first consultation of GPT-6.2 Astra (2026-12-14) is in
[`09-astra-consultation-1.md`](09-astra-consultation-1.md).
