# Newstent v2 — Media Monitoring & Reporting Automation (Hermes Agent + MCP + Python Core)

Sistem otomasi *end-to-end* untuk pengolahan data *media monitoring* **Newstensity (Binokular)** berbasis arsitektur **3 Lapis (*Tool-Backed Agent*)**:
1. **Hermes Agent** — Antarmuka interaksi multi-channel (Dashboard/CLI/Telegram/WA/Slack), *orchestration*, & *Skills*.
2. **Newstent MCP Server (`mcp_server/`) & Skills (`skills/`)** — Jembatan *Tools* tervalidasi `Pydantic` + SOP *Excel-in-the-Loop QC* & *Rulebook* presentasi Binokular.
3. **Deterministic Python Core (`src/` + PostgreSQL 16)** — Pembersihan data, *cutoff* & jam `00:00`, 3-lapis deduplikasi, *Custom Media Tier*, 3-Pass Cloud AI (`DeepSeek-Flash` / *fallback*), 3-tingkat *Spokesperson*, *Auto-Pivot* & *Chart* dinamis (`pivot_config`), hingga 3 output akhir (**Excel Unified `News`, PPTX Template / Consulting Deck, & Teks Wording**).

> **Catatan Arsip v1:** Implementasi v1 berbasis Local Web UI (Next.js + FastAPI) telah diarsipkan secara utuh pada branch Git **`archive/v1-webui`**.

---

## Struktur Direktori Proyek

```text
Newstensity/
├── docs/
│   ├── 01_BUSINESS_REQUIREMENTS.md      # BRD + Kebutuhan Fungsional/Non-Fungsional & KPI
│   └── 02_SYSTEM_ARCHITECTURE_DESIGN.md # Desain Arsitektur v2, MCP Tools, Skills, DB, & Config
├── mcp_server/                          # Newstent MCP Server (FastMCP) — Tahap Build v2
├── skills/                              # SKILL.md & slide-rules.md untuk Hermes Agent — Tahap Build v2
├── src/                                 # Core Engine Python Deterministik (Teruji pytest)
│   ├── cleaning/                        # Ingestion, Cutoff 00:00, 3-Layer Dedup, Media Lookup, URL Matcher
│   ├── ai_engine/                       # 3-Pass Async LLM, Pydantic Schemas, Spokesperson 3-Tier
│   ├── pivot/                           # Dynamic pivot_config Engine, Competitor, report_payload.json
│   ├── generators/                      # Excel Unified News, PPTX Generator/Checker, Wording
│   └── db/                              # SQLAlchemy 2.0 + PostgreSQL 16 Repositories (6 tabel)
├── clients/                             # Folder per klien: config.yaml & template PPTX
├── data/                                # Runtime data: raw/, jobs/, output/
├── tests/                               # Unit & Integration Tests (pytest)
├── docker-compose.yml                   # Stack lokal: PostgreSQL 16 (pgvector) & Hermes Agent
├── .env & .env.example                  # API Keys & DATABASE_URL
├── .gitignore
├── pyproject.toml & requirements.txt
└── README.md
```

---

## Roadmap Migrasi & Pengembangan v2

| Tahap | Status | Fokus Utama | Lokasi / Dokumen |
| :--- | :--- | :--- | :--- |
| **Phase 1–2 (v2 Docs)** | ✅ Selesai | Penyelarasan *Business Requirements* & *System Architecture Design* (Hermes + MCP + Skills + *Excel-in-the-Loop QC*). | [01_BUSINESS_REQUIREMENTS.md](./docs/01_BUSINESS_REQUIREMENTS.md), [02_SYSTEM_ARCHITECTURE_DESIGN.md](./docs/02_SYSTEM_ARCHITECTURE_DESIGN.md) |
| **Core Engine (`src/`)** | ✅ Teruji | Modul Cleaning, SQLite 6 tabel (`human_qc` cache), 3-Pass AI, Dynamic Pivot, & 3 Output Generators. | `src/`, `tests/` |
| **Build v2: DB, MCP & Skills** | ⏳ Berikutnya | Migrasi `src/db/` ke PostgreSQL 16 (`SQLAlchemy` + `docker-compose.yml`), implementasi `mcp_server/server.py`, `apply_qc_from_excel`, `check_pptx_deck`, `skills/newstent-analyst/SKILL.md`, & `slide-rules.md`. | `src/db/`, `mcp_server/`, `skills/` |
| **Integrasi Hermes & QA** | ⏳ Mendatang | Setup Hermes Agent (WSL2/Docker), sambungkan MCP Server, dan uji *end-to-end* 1 kasus nyata. | — |
