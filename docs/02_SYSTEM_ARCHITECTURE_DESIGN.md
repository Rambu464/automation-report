# System Architecture & Technical Design Document (v2 — Newstent Automation)
*(Dokumen Desain Arsitektur, MCP Server, Skills, Database, & Spesifikasi Teknis — Untuk Developer & AI Engineer)*

> **Konteks Dokumen:** Dokumen ini menggabungkan spesifikasi teknis **SRS** dan **SAD** untuk arsitektur **v2 (Hermes Agent + Newstent MCP Server + Skills + Deterministic Python Core)** berdasarkan kebutuhan bisnis pada [01_BUSINESS_REQUIREMENTS.md](./01_BUSINESS_REQUIREMENTS.md). Arsitektur v1 berbasis Next.js + FastAPI telah diarsipkan pada branch Git `archive/v1-webui`.

---

## 1. Arsitektur 3 Lapis v2 (*Tool-Backed Agent Architecture*)

Untuk menggabungkan **fleksibilitas interaksi *Full Agentic*** (Hermes Agent) dengan **akurasi deterministik 100%** pada angka *Pivot* dan pasangan `Nama Media` ↔ `URL`, sistem dibagi menjadi **3 lapisan tegas**:

```mermaid
flowchart TD
    User["Analis / Mentor<br/>(Dashboard Hermes / CLI / Telegram / WA / Slack)"] <--> Hermes["Layer 1: Hermes Agent (Interface & Orchestrator)<br/>- Planning, Chat Multi-Channel, Persistent Memory, Cron<br/>- Membaca SOP dari skills/ (SKILL.md & slide-rules.md)<br/>- Wajib Approval Gate sebelum edit config permanen"]

    Hermes <-->|"MCP Protocol (stdio / SSE)"| MCP["Layer 2: Newstent MCP Server (mcp_server/server.py)<br/>Membungkus seluruh fungsi bisnis menjadi Tools tervalidasi Pydantic:<br/>- Config, Custom Tier, & Takedown Tools<br/>- Cleaning & 3-Pass AI Tools (-> draft_qc.xlsx)<br/>- apply_qc_from_excel (Excel-in-the-Loop QC Sync)<br/>- Pivot, Export 3 Deliverables, & check_pptx_deck"]

    MCP <--> Core["Layer 3: Deterministic Python Core (src/)<br/>- src/cleaning/ (Ingestion, Cutoff 00:00, 3-Layer Dedup, Media Lookup)<br/>- src/ai_engine/ (3-Pass Async Micro-Batching + Spokesperson 3-Tier)<br/>- src/pivot/ (Dynamic pivot_config + Competitor Curation)<br/>- src/generators/ (Excel Unified News, PPTX Template/Consulting, Wording)"]

    Core <--> DB[("PostgreSQL 16 (Docker Lokal)<br/>pgvector/pgvector:pg16<br/>(6 Tabel + SQLAlchemy 2.0)")]
    Core <--> Files["Workspace Lokal<br/>- clients/<id>/config.yaml & templates<br/>- data/jobs/<job_id>/ (draft_qc & outputs)"]
```

### Prinsip Arsitektur Kunci:
1. **Hermes Tidak Boleh Menghitung Excel/Pivot Manual:** Hermes dilarang menulis script `execute_code` dadakan untuk memanipulasi tabel berita/Pivot; seluruh proses wajib memanggil **MCP Tools** yang membungkus modul teruji di `src/`.
2. **Zero Media–URL Mismatch:** AI tidak pernah menulis ulang `Nama Media` atau `Page/URL`; AI hanya mengembalikan klasifikasi berbasis indeks integer `idx`, lalu Python menggabungkannya kembali ke baris asli melalui `ID`.
3. **Excel-in-the-Loop QC:** Karena antarmuka berbasis chat tidak ideal untuk *inline editing* 800 baris, Hermes mengeluarkan **`draft_qc.xlsx`** untuk diedit analis di Microsoft Excel, lalu membacanya kembali lewat tool `apply_qc_from_excel`.

---

## 2. Alur Pipeline End-to-End Teknis (v2)

```mermaid
flowchart TD
    Start["1. Input Manual Analis<br/>Unduh .xls with Statements -> Kirim ke Hermes<br/>(Beserta client_id, report_type, cutoff, & opsional link Req Upload/Takedown)"] --> Clean["2. MCP: run_cleaning (src/cleaning/pipeline.py — 0 Token)<br/>- Baca .xls via python-calamine<br/>- Split Date/Time, Filter Cutoff, Flag Jam 00:00<br/>- Regex Noise & Spam Iklan/SEO + 3-Layer Deduplication<br/>- Lookup Custom Tier (client_media_tier -> Fallback Raw Tier)<br/>- Cek Newswire, Req Upload, Takedown & takeout_registry"]

    PG[("PostgreSQL 16 (Docker Lokal)<br/>newstent_db (6 Tabel)")] <--> Clean
    Config["clients/<id>/config.yaml<br/>(Takeout, Newstrend, Custom Columns,<br/>pivot_config + chart_type, Brief)"] --> AI

    Clean --> AI["3. MCP: run_ai_classification (src/ai_engine/pipeline.py)<br/>- Pass 1: Async Micro-Batch (25-35 rep/call) + Integer ID Mapping<br/>  + Priority Lookup ai_batch_cache (human_qc -> versioned ai)<br/>- Pass 2: Global Canonical Newstrend + negative_issue_memory<br/>- Spokesperson 3-Tingkat (Statements -> Content -> '0') + Dedup ID & Name"]
    PG <--> AI

    AI --> Draft["4. Output Sementara: draft_qc.xlsx<br/>Hermes laporkan ringkasan anomali:<br/>(Jumlah Keep/Takeout, Flag 00:00, Spokesperson = 0)<br/>-> BERHENTI & Minta Review Analis di Microsoft Excel"]

    Draft -->|"Analis kirim balik file Excel yang sudah di-QC"| SyncQC["5. MCP: apply_qc_from_excel<br/>- Diff baris yang diubah analis di Excel<br/>- Upsert koreksi ke ai_batch_cache (source: 'human_qc')<br/>- Update takeout_registry & negative_issue_memory"]
    SyncQC --> PG

    SyncQC --> Pivot["6. MCP: run_pivot_and_export (src/pivot/ & src/generators/)<br/>- Hitung Pivot & configured_pivots HANYA dari Status_Takeout == 'Keep'<br/>- Kurasi 2-3 berita kompetitor (POV Kompetitor & Tier)<br/>- Lahir report_payload.json (Single Source of Truth)<br/>- Pass 3 LLM: narrative.json (Action Title sesuai slide-rules.md)"]

    Pivot --> Out1["Output 1: Excel Final (.xlsx)<br/>- Sheet News (Unified Keep + Takeout abu-abu + AutoFilter)<br/>- Sheet Statements (Dedup ID & Name)<br/>- Sheet Pivot (COUNTIFS Keep + Native Charts)"]
    Pivot --> Out2["Output 2: PPTX / PDF<br/>- Mode Template Klien ATAU Consulting Deck<br/>- Wajib lulus MCP: check_pptx_deck (+ opsional Visual QA PNG)"]
    Pivot --> Out3["Output 3: Teks Wording (.txt)<br/>Siap copy-paste ke email (100% sinkron dgn PPTX)"]
```

---

## 3. Spesifikasi Cloud AI, Tarif Resmi DeepSeek API, & Optimasi Token

### A. Pemilihan Model & Tarif Resmi DeepSeek API (`api-docs.deepseek.com`)
| Peran di Sistem | Model & Provider | Tarif Resmi per 1M Token | Keterangan |
| :--- | :--- | :--- | :--- |
| **Batch Classifier & Normalizer (Primary)** | **`DeepSeek-Flash`** (`V4.1-Flash` via DeepSeek API / OpenRouter) | **Off-Peak (< 08.00 WIB & *Weekend*, diskon 50%):** \$0.003 Hit / \$0.15 Miss / \$0.60 Out<br>**Peak (Senin–Jumat 08.00–11.00 & 13.00–17.00 WIB):** \$0.006 Hit / \$0.30 Miss / \$1.20 Out | Presisi tinggi pada aturan klien, *Automatic Context Caching* (diskon s.d. 98% pada *Cache Hit*), 100% *OpenAI-compatible*. |
| **Executive Narrative / Consulting Deck (Pass 3)** | **`DeepSeek-V4-Pro`** *(opsional)* / **Claude Sonnet** / **Gemini 2.5 Pro** | **DeepSeek-V4-Pro:** Off-Peak \$0.022 Hit / \$0.66 Miss / \$1.98 Out (Peak 2×) | Dipanggil hanya 1–2× di akhir untuk kualitas *Action Title* & *storytelling* konsultan. |
| **Hermes Agent Orchestrator & Visual QA** | Model dengan *tool-calling* & *vision* kuat (OpenRouter: Claude / GPT-4o / Gemini 2.5 Flash-Pro / DeepSeek) | Sesuai provider aktif di Hermes | Mengatur pemanggilan MCP Tools, *approval gate*, dan inspeksi PNG slide (bila *Visual QA* diaktifkan). |
| **Fallback Batch Models** | **Qwen 2.5 72B / Qwen 3**, **Llama 3.3 70B (Groq)**, **Gemini 2.5 Flash** | Free Tier / \$0.12 – \$0.59 / 1M Token | *Auto-fallback* via `base_url` jika endpoint utama mengalami lonjakan trafik pagi. |

### B. 6 *Cost Guardrails* pada Jalur Data (800 Baris ≈ 85k–115k Token = ~Rp 335 *Off-Peak* / ~Rp 665 *Peak*)
1. **Pre-Takeout Mekanis (0 Token):** Regex judul `"Iklan - ..."`, artikel SEO rutin, `Newswire`, dan `takeout_registry` langsung ditandai `Takeout` di Python.
2. **3-Layer Deduplication & Cross-Media Clustering (`rapidfuzz` ≥ 90%):** Rilis kembar di banyak media hanya dikirim **1 perwakilan** (`Is_Cluster_Rep == True`) ke LLM, lalu hasilnya di-*fan-out* ke seluruh anggota klaster (`Cluster_ID`).
3. **Smart Context Slicing & Noise Stripping:** Menghapus *"Baca Juga"* via Regex lalu memotong `Content` menjadi *snippet* padat (~100–120 token).
4. **Temporary Integer ID Mapping:** Mengirim indeks `1..35` ke LLM (tidak pernah mengirim hash `ID` 64-karakter maupun `Page/URL`).
5. **Selective Spokesperson Extraction:** LLM hanya mengekstrak narasumber dari `Content` jika `has_stmt == False` (sheet `Statements` kosong).
6. **PostgreSQL `ai_batch_cache` dengan Proteksi `human_qc`:** *Re-run*, *Weekly*, dan *Monthly Report* untuk berita yang sudah pernah diproses memakan **0 token (Rp 0)**.

---

## 4. Desain Database PostgreSQL 16 (Docker Compose Lokal)

Dikelola melalui `src/db/database.py` dan `src/db/repositories.py` (*Repository Pattern*) menggunakan **`SQLAlchemy 2.0` + `psycopg`** yang dikonfigurasi lewat `DATABASE_URL` di `.env`:
- **Operasional / Produksi Lokal (Docker Compose):** `postgresql+psycopg://newstent:***@localhost:5440/newstent` menggunakan image **`pgvector/pgvector:pg16`** (port `5440:5432` agar tidak bentrok dengan proyek lain + migrasi skema via **`Alembic`**, siap untuk *multi-user* terpusat maupun ekspansi *semantic search* arsip berita lintas tahun).
- **Unit Test (`pytest`):** Menggunakan *in-memory* SQLite (`sqlite:///:memory:`) secara otomatis agar *test suite* tetap berjalan cepat tanpa ketergantungan container aktif.

Skema mencakup **7 tabel utama** (dengan siklus state 2-tahap eksplisit `draft → stage1_running → awaiting_qc → stage2_running → completed` agar analis dapat merevisi QC & mengulang Tahap 2 Pivot/Export tanpa mengulang Tahap 1):

```mermaid
erDiagram
    PROJECTS {
        string project_id PK
        string name
        string client_id
        string report_type "daily | weekly | monthly | adhoc | crisis"
        string cutoff_datetime
        string latest_job_id
        string status "draft | stage1_running | awaiting_qc | stage2_running | completed | failed"
        int total_raw
        int total_clean
        int total_takeout
        datetime created_at
        datetime updated_at
    }

    AGENT_TRACES {
        string trace_id PK
        string project_id
        string stage "stage1_clean | stage1_ai | qc_sync | stage2_export | check_deck"
        string agent_name
        string prompt_version
        jsonb tool_calls
        int token_usage
        int latency_ms
        string verifier_status "passed | revised | warning"
        int revision_count
        datetime created_at
    }

    TAKEOUT_REGISTRY {
        string report_id PK
        string client_id
        string page_url
        string normalized_url
        string status_takeout "Takeout"
        string alasan_spam
        int is_sensitive_negative
        date recorded_date
    }

    NEGATIVE_ISSUE_MEMORY {
        string issue_hash PK
        string client_id
        string nama_isu
        string canonical_newstrend
        string locked_sentiment "negative"
        date last_seen
    }

    CLIENT_MEDIA_TIER {
        string client_id PK
        string media_key PK "Domain bersih (Online) atau Media Name (Print/Elek)"
        string media_name
        string custom_tier "Tier 1 | Tier 2 | Tier 3"
        datetime updated_at
    }

    MEDIA_MASTER_HYPESTAT {
        string domain PK
        string media_name
        string tier_bino
        string client_custom_tier_json
        string media_type_detail "Organik | Newswire | Media Bazar"
        int hypestat_daily_visitor
        int media_value
    }

    AI_BATCH_CACHE {
        string cache_key PK "sha256(ID:cfg:prompt:model) atau sha256(human_qc:client:ID)"
        string json_result "JSON hasil AI (source: ai) atau koreksi QC (source: human_qc)"
        datetime created_at
    }
```

### Aturan Penting Lookup & Cache:
- **Waterfall Media Tier:** (1) Cek `client_media_tier` milik klien aktif → (2) *Fallback* ke kolom `Tier` bawaan raw `.xls` Newstensity. Deteksi domain `Newswire` & `Media Bazar` dikelola di konfigurasi backend (`DEFAULT_NEWSWIRE_DOMAINS`).
- **Anti-Stale & Proteksi Koreksi Analis (`ai_batch_cache`):**
  - Hasil AI disimpan dengan `cache_key = sha256(ID : config_hash : PASS1_PROMPT_VERSION : model_name)` dan `"source": "ai"`.
  - Koreksi manual analis (dari `apply_qc_from_excel`) disimpan dengan `"source": "human_qc"` pada key berversi **dan** key stabil `sha256("human_qc" : client_id : ID)` (termasuk sinkronisasi ke `ID` perwakilan klaster). Pass 1 selalu mengecek key `human_qc` lebih dulu sehingga koreksi analis **tidak pernah tertimpa** meski prompt/model berubah.

---

## 5. Modul Inti: 3-Layer Deduplikasi & 3-Tingkat *Spokesperson*

### A. 3-Layer Deduplication, Subdomain-to-Root Lookup, & Content Quality Gate (`src/cleaning/` — 0 Token AI)
1. **Subdomain-to-Root Media Lookup (`media_lookup.py`):** Cek *exact domain* dulu (misal `asia.nikkei.com`), lalu *strip subdomain bertahap* (`nasional.kompas.com` → `kompas.com`, `ekonomi.bisnis.com` → `bisnis.com`) sebelum *fallback* ke `Tier` bawaan `.xls`.
2. **Content Quality Gate (`sanitizer.py`):** Mendeteksi halaman blokir (*Cloudflare / 403 Forbidden / boilerplate error*) atau teks bersih `< 250 karakter`, membersihkan teks sampahnya, lalu menandainya `content_status = "title_only"` agar LLM tidak salah menilai sentimen dari teks error.
3. **3-Layer Deduplication (`deduplicator.py`):**
   - **Lapis 1 (*Normalized URL Duplicate*):** Strip `?utm_*`, `?page=*`, `m.`/`www.` → duplikat ditandai `Takeout` (`"Duplikat URL Persis"`). *(Plus cek `ID` lintas file saat kompilasi Monthly)*.
   - **Lapis 2 (*Same-Media Near-Duplicate* — Syarat Ganda `AND`):** Pada `Media Name` sama, hanya ditandai `Takeout` jika `Title ≥ 90% AND Content ≥ 90%`. Jika hanya `Title` mirip tapi `Content < 90%`, tetap `Keep` dengan penanda `Flag_Near_Dup`.
   - **Lapis 3 (*Cross-Media Token-Saving Grouping*):** Berita rilis kembar (`Content ≥ 90%`) di **media resmi berbeda** tetap `Keep` semua barisnya, namun dikelompokkan dalam 1 `Cluster_ID` agar hanya 1 perwakilan dikirim ke AI.

### B. 3-Tingkat Ekstraksi *Spokesperson* & Anti-Duplikat (`src/ai_engine/spokesperson.py`)
1. **Deduplikasi `Statements`:** Hapus duplikat `Report id` (simpan baris terlengkap) dan normalisasi nama (`normalize_speaker_name()` — trim spasi, *case-insensitive*) agar **0 duplikat `ID` dan 0 duplikat `Name`** di sheet `Statements` maupun rekap Pivot `Top Spokesperson`.
2. **Logika 3-Tingkat:** (1) Ambil dari sheet `Statements` via `Report id == ID` (0 token) → (2) Jika kosong, LLM ekstrak dari `Content` → (3) Jika tetap tidak ada, wajib isi **`0`** (tidak boleh *blank*).

---

## 6. Spesifikasi *Newstent MCP Server* (`mcp_server/server.py`) & *Skills* (`skills/`)

### A. Daftar MCP Tools (`FastMCP` — Tervalidasi `Pydantic`)
| Kategori | Nama MCP Tool | Fungsi & Modul `src/` yang Dipanggil |
| :--- | :--- | :--- |
| **Client & Config** | `list_clients` / `get_client_config` | Membaca daftar klien dan isi `clients/<client_id>/config.yaml`. |
| **Client & Config** | `update_client_config` | Memperbarui `config.yaml` (misal tambah `custom_columns` atau `pivot_config`) dengan validasi `Pydantic`. *(Wajib Approval Gate dari analis di chat)*. |
| **Media & Takedown** | `import_custom_tier` | Mengimpor file Excel/CSV *Custom Media Tier* per klien ke `client_media_tier`. |
| **Media & Takedown** | `manage_takedowns` | Menambah/melihat/menghapus daftar URL takedown permanen di `takeout_registry`. |
| **Pipeline Step 1** | `run_cleaning` | Membuat `project` + menjalankan `src/cleaning/pipeline.py` (cutoff, jam `00:00`, 3-layer dedup, custom tier, newswire, cek `Req Upload`/`Takedown`). Mengembalikan ringkasan metrik anomali. |
| **Pipeline Step 2** | `run_ai_classification` | Menjalankan `src/ai_engine/pipeline.py` (Pass 1 + Pass 2 + 3-Tier Spokesperson) dan mencetak **`draft_qc.xlsx`** untuk review analis. |
| **Pipeline Step 3 (QC)** | `apply_qc_from_excel` | Membaca file `draft_qc.xlsx` yang telah diedit analis di Microsoft Excel, menghitung *diff* perubahan, lalu menyinkronkannya ke `ai_batch_cache` (`human_qc`), `takeout_registry`, dan `negative_issue_memory`. |
| **Pipeline Step 4** | `run_pivot_and_export` | Menjalankan `src/pivot/engine.py` (strict `Keep` only) + Pass 3 Narrative + `src/generators/` untuk menghasilkan **Excel Final (`.xlsx`)**, **PPTX/PDF** (Mode *Template* atau *Consulting Deck*), dan **Wording (`.txt`)**. |
| **Quality Assurance** | `check_pptx_deck` | Validator mekanis Python (0 token, terinspirasi `check_deck.py`): mengecek *unreplaced `{{placeholder}}`*, teks melebihi batas kotak (*overflow risk*), grafik/tabel kosong, kecocokan angka/URL, serta opsional merender slide ke PNG (via LibreOffice) untuk *Visual QA*. |

### B. Struktur *Skills* untuk Hermes Agent (`skills/`)
1. **`skills/newstent-analyst/SKILL.md`:**
   - **Conversational Brief Intake (Pra-Tahap 1):** Untuk klien baru, Hermes memetakan profil dari percakapan santai analis, bertanya balik singkat untuk detail yang kurang (*entitas, aturan takeout, custom columns, pivot_config*), menampilkan draf `config.yaml` untuk konfirmasi (*Approval Gate*), baru menyimpannya.
   - **SOP Eksekusi 2-Tahap (`awaiting_qc`):** Urutan wajib pemanggilan MCP Tools (`run_cleaning` → `run_ai_classification` → **WAJIB berhenti di status `awaiting_qc` & kirim `draft_qc.xlsx` ke analis** → tunggu balasan Excel QC → `apply_qc_from_excel` → `run_pivot_and_export` → `check_pptx_deck`).
   - **Bounded Self-Correction (Max 1–2 Putaran):** Jika `check_pptx_deck` mendeteksi *overflow* atau *placeholder* tertinggal, Hermes melakukan revisi terarah maksimal 1–2× lalu melampirkan *warning flag* (mencegah *infinite loop*).
   - **Larangan & Audit:** Larangan keras memodifikasi angka Pivot manual atau menulis ulang URL/Nama Media tanpa `report_payload.json`, serta wajib menampilkan ringkasan biaya/durasi dari tabel `agent_traces` di akhir laporan.
2. **`skills/binokular-deck/references/slide-rules.md`:**
   - Rulebook gaya presentasi Binokular (adaptasi konsep `jinba-consulting-pptx-skill` dalam Bahasa Indonesia): aturan **Action Title** (judul slide berupa kesimpulan angka, bukan label generik), **1 dokumen = 1 istilah konsisten**, larangan frasa klise AI, dan aturan tata letak bersih untuk *Consulting Deck*.

---

## 7. Skema Konfigurasi Klien (`clients/<client_id>/config.yaml`)

```yaml
client_id: "bri"
client_name: "Bank Rakyat Indonesia (BRI)"
focus_type: "brand_and_competitor" # brand_only | brand_and_competitor | crisis

takeout_rules:
  auto_takeout_newswire: true
  exclude_pure_ads: true
  content_noise_patterns:
    - "(?i)baca juga\\s*:.*"
    - "(?i)cek berita lainnya.*"
  regex_spam_patterns:
    - "^Iklan\\s*[-–:]"
    - "Tabel Angsuran KUR|Syarat Pengajuan KUR|Saldo KKS.*(PKH|BPNT)"
  client_specific_exclusions:
    - "Berita yang murni bersifat iklan, promo diskon/undian tanpa substansi korporasi"
  sync_sensitive_negative_to_monthly: true

newstrend_rules:
  evaluate_from_content: true
  sentence_style: "active_sentence"
  max_words: 12
  enforce_negative_consistency: true
  sentiment_wording_hints:
    negative: "Biasanya diawali 'Kasus ...'"
    neutral: "Biasanya diawali 'Tanggapan ...'"
    positive: "Kalimat aktif langsung (misal: 'BRI Salurkan Pembiayaan UMKM...')"

media_and_spokesperson:
  classify_content_type: ["Rilis", "Organik"]
  custom_tier:
    enabled: true
    client_key: "bri"
    excel_column_name: "TIER BRI"
    fallback_to_bino_tier: true
  spokesperson_fallback_to_content: true
  spokesperson_missing_value: "0"

# Custom Columns — Kolom Tambahan Klien (kompatibel mundur dengan `adhoc_columns`)
custom_columns:
  - name: "Kluster"
    description: "Korporasi & Keuangan, UMKM & KUR, Layanan Digital, CSR, atau Hukum/Kriminal"
  - name: "Paid_Earned"
    description: "'Paid' (advertorial/rilis berbayar/media bazar) atau 'Earned' (organik jurnalis)"

# Konfigurasi Request Pivot & Bentuk Chart Per Klien (100% Deterministik di Python)
pivot_config:
  - id: "sentiment_dist"
    title: "Distribusi Sentimen"
    row_field: "Sentiment"
    metric: "count"             # count | sum_views | sum_pr_value
    top_n: 10
    include_percentage: true
    chart_type: "donut"         # none | bar | horizontal_bar | stacked_bar | pie | donut | line
    chart_target: "both"        # excel | pptx | both
    enabled: true
  - id: "top_newstrends"
    title: "Top Newstrends vs Sentiment"
    row_field: "Newstrends"
    col_field: "Sentiment"
    metric: "count"
    top_n: 10
    include_percentage: true
    chart_type: "stacked_bar"
    chart_target: "both"
    enabled: true

competitors:
  enabled: true
  entities: ["Bank Mandiri", "BCA", "BNI", "BTN"]
  evaluate_using_competitor_pov: true
  daily_highlight_count_per_sentiment: 3
  prioritize_by_media_tier: ["Tier 1", "Tier 2", "Tier 3"]

output_templates:
  pptx_mode: "client_template"  # client_template | consulting_deck
  pptx_template_path: "clients/bri/template_daily.pptx"
  excel_template_path: null
  wording_include_sosmed_block: false
```

---

## 8. Kontrak Data (*Data Dictionary*) & Spesifikasi 3 Output Utama

### A. Ringkasan Kolom Sheet `News` (Unified Clean + Takeout)
- **Kolom Standar Newstensity:** `ID` (PK), `Title`, `Content`, `Date` & `Time` (dipecah), `Media Name`, `Page/URL` (terkunci 100% di Python), `Media Type`, `Media Tier` / `TIER <KLIEN>`, `Oplah/Daily Visitor`.
- **Kolom Enriched & AI:** `Sentiment`, `Newstrends` (kalimat aktif), `Nama_Isu`, `Status_Takeout` (`Keep`/`Takeout`), `Alasan_Spam`, `Flag_Cutoff_00`, `Content_Type` (`Rilis`/`Organik`), `Media Type Detail`, `Spokesperson`, `Jabatan`, `Status_Req_Upload`, serta seluruh `custom_columns` (`Kluster`, `Paid_Earned`, dll.).

### B. Spesifikasi 3 Deliverable (Semua Bersumber dari `report_payload.json`)
1. **Excel Final (`.xlsx` via `xlsxwriter` / `openpyxl`):**
   - **Sheet `News`:** Gabungan `Keep` (atas) + `Takeout` (bawah, *highlight* abu-abu `#F2F2F2`) + **AutoFilter** header + *Conditional Formatting* (kuning `00:00`, warna sentimen) + *clickable URL*.
   - **Sheet `Statements`:** Terfilter `Keep` & bebas duplikat `Report id` dan `Name`.
   - **Sheet `Pivot`:** Rumus dinamis **`COUNTIFS`/`SUMIFS` dengan filter ketat `Status_Takeout == "Keep"`** + *Native Excel Chart* mengikuti `pivot_config`.
2. **Report Visual (`.pptx` / `.pdf` via `python-pptx` + `matplotlib`):**
   - Mendukung **Mode *Template Klien*** (*Key Matching* via `{{placeholder}}` & *Selection Pane* `shape.name`) serta **Mode *Consulting Deck*** (*Action Title* & *layout archetypes* sesuai `slide-rules.md`).
   - Wajib melewati validator **`check_pptx_deck`** sebelum dikirim ke analis.
3. **Teks *Wording* Pengantar Email (`.txt`):**
   - Dihasilkan dari `report_payload.json` + `narrative.json` sehingga 100% sinkron dengan Excel & PPTX.

---

## 9. Tech Stack & Struktur Direktori Proyek v2

```text
Newstensity/
├── docs/
│   ├── 01_BUSINESS_REQUIREMENTS.md      # BRD + Kebutuhan Fungsional/Non-Fungsional & KPI
│   └── 02_SYSTEM_ARCHITECTURE_DESIGN.md # Arsitektur 3-Layer v2, MCP, Skills, DB, & Config
├── mcp_server/                          # Layer 2: Newstent MCP Server (FastMCP) — v2 Build
├── skills/                              # Layer 2: SKILL.md & slide-rules.md untuk Hermes Agent
├── src/                                 # Layer 3: Core Engine Python Deterministik (Teruji pytest)
│   ├── cleaning/                        # Ingestion, Cutoff, 3-Layer Dedup, Media Lookup, URL Matcher
│   ├── ai_engine/                       # 3-Pass Async LLM, Pydantic Schemas, Spokesperson 3-Tier
│   ├── pivot/                           # Dynamic pivot_config Engine, Competitor, report_payload.json
│   ├── generators/                      # Excel Unified News, PPTX Generator/Checker, Wording
│   └── db/                              # SQLAlchemy 2.0 + PostgreSQL Repositories (6 tabel)
├── clients/                             # Folder per klien: config.yaml & template_daily.pptx
├── data/                                # Runtime data: raw/, jobs/, output/
├── tests/                               # Unit & Integration Tests (pytest)
├── docker-compose.yml                   # Stack lokal: PostgreSQL 16 (pgvector) & Hermes Agent
├── .env & .env.example                  # API Keys & DATABASE_URL
├── .gitignore
├── pyproject.toml & requirements.txt
└── README.md
```

| Komponen | Teknologi / Library | Kegunaan |
| :--- | :--- | :--- |
| **Agent Harness & Interface** | **Hermes Agent** *(Docker Compose / WSL2)* | Interface multi-channel (Dashboard/CLI/Telegram/WA/Slack), *orchestration*, *memory*, & eksekusi *Skills*. |
| **MCP Bridge** | **`mcp` (`FastMCP`)** | Mengekspos seluruh modul `src/` sebagai *Tools* terstandar untuk Hermes Agent. |
| **Core Data & Excel** | `Python 3.11+`, `pandas`, `python-calamine`, `xlsxwriter`, `openpyxl`, `rapidfuzz` | Baca `.xls` cepat, deduplikasi 3 lapis, *Auto-Pivot*, dan pembuatan Excel ber-rumus dinamis + *Native Chart*. |
| **Cloud AI & Validation** | `openai` SDK (async), `pydantic`, `PyYAML` | 3-Pass micro-batching ke DeepSeek/OpenRouter/Fallback dengan skema JSON ketat. |
| **Database & Cache** | **PostgreSQL 16 (`pgvector/pgvector:pg16`, port `5440`)**, `SQLAlchemy 2.0`, `Alembic`, `psycopg[binary]` | Persistensi 7 tabel *state* (termasuk `agent_traces`), `ai_batch_cache` (`human_qc`), `takeout_registry`, `negative_issue_memory`, & *Custom Tier* (dengan SQLite `:memory:` khusus untuk `pytest`). |
| **Report & QA** | `python-pptx`, `matplotlib`, `LibreOffice` *(opsional Visual QA)* | Perakitan PPTX (*Template* / *Consulting Deck*), validator `check_pptx_deck`, dan render PNG/PDF. |
