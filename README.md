# Video AI Agent (`agente_video`)

Dashboard todo-en-uno para automatización de videos con **FastAPI (Python)** en el backend y **Vue 3 + TypeScript + Tailwind CSS** en el frontend, ejecutado desde un único repositorio y servidor.

## Flujo automatizado (Fase 2)

Desde la pestaña **Flujo** pegas una URL, escribes las instrucciones e inicias. Cada nodo se actualiza en vivo por SSE:

1. **Inicio**: valida la entrada y crea la ejecución.
2. **yt-dlp**: descarga el video de la fuente (`storage/downloads/<run>/`).
3. **Whisper**: transcribe con whisper.cpp a través del servidor MCP de MakeMyClip.
4. **OpenAI Agent**: elige los fragmentos (JSON estructurado, `OPENAI_MODEL`).
5. **FFmpeg**: corta y codifica cada clip en `storage/renders/<run>/`.
6. **Fin**: los clips quedan disponibles en **Renders** con vista previa y descarga.

## Requisitos locales

- Python `>= 3.12`
- Node.js `>= 20` y `pnpm >= 10`
- **Node.js `>= 22`** para el servidor MCP de MakeMyClip (`@makemyclip/editor`)
- `ffmpeg` y `ffprobe` en `PATH`
- `yt-dlp` (instalado con las dependencias de Python)
- **whisper.cpp**: binario `whisper-cli` y un modelo `ggml` multilingüe (p. ej. `ggml-base.bin`; `ggml-small.bin` mejora el español)
- Una `OPENAI_API_KEY` válida

## Instalación

```bash
cp .env.example .env        # completa OPENAI_API_KEY y las rutas de MakeMyClip/whisper
make setup-back
make setup-front
make migrate                # crea storage/app.db con flow_runs, flow_steps y renders
```

Para MakeMyClip usa Node 22 aunque tu sistema tenga otra versión por defecto, por ejemplo con una ruta absoluta en `MAKEMYCLIP_MCP_COMMAND`. Si usas `nvm`, la ruta suele ser `~/.nvm/versions/node/v22.x/bin/npx`.

## Desarrollo

En dos terminales:

```bash
# Terminal 1 — Backend FastAPI (http://127.0.0.1:8000)
make dev-back

# Terminal 2 — Frontend Vite con proxy a /api y /ws (http://127.0.0.1:5173)
make dev-front
```

## Modo todo-en-uno (producción local)

Compila el frontend y levanta un único servidor FastAPI sirviendo API + dashboard en `http://127.0.0.1:8000`:

```bash
make serve
```

## Validación y calidad

```bash
make lint        # ruff check app tests
make typecheck   # mypy app + vue-tsc --noEmit
make test        # pytest
make build-front # build de producción Vue
make check       # ejecuta toda la suite anterior
```

## Estructura principal

```text
agente_video/
├── app/
│   ├── main.py                  # FastAPI app, lifespan y fallback SPA
│   ├── core/                    # Settings (pydantic-settings) y dependencias
│   ├── db/                      # Base declarativa y AsyncSession SQLite
│   ├── models/                  # FlowRun, FlowStep, Render (SQLAlchemy)
│   ├── schemas/                 # Esquemas Pydantic v2
│   ├── repositories/            # Acceso a datos
│   ├── services/                # Runner del flujo, bus de eventos SSE, health
│   ├── routers/                 # Endpoints /api/* (health, flows, renders)
│   └── agent/
│       ├── mcp/                 # Cliente stdio de MakeMyClip (transcripción)
│       ├── orchestrator/        # Planificador OpenAI de clips
│       └── tools/               # yt-dlp, FFmpeg y contratos (Protocol)
├── alembic/                     # Migraciones async SQLite
├── frontend/                    # SPA Vue 3 + TS + Vite + Tailwind + Pinia
├── storage/                     # Carpetas locales (downloads, transcripts, renders, tmp)
└── tests/                       # Suite pytest + httpx AsyncClient
```
