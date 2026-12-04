# Business Requirements & Functional Specification (v2 — Newstent Automation)
*(Dokumen Kebutuhan Bisnis, Operasional, Ruang Lingkup, & Kriteria Kelulusan — Untuk Manajemen, Mentor, dan Tim Analis)*

> **Catatan Dokumen:** Dokumen ini menggabungkan esensi **BRD (*Business Requirements Document*)** dan **Kebutuhan Fungsional/Non-Fungsional (SRS)** untuk arsitektur **v2 (Hermes Agent + Newstent MCP Server + Deterministic Python Core + PostgreSQL 16)**. Untuk rancangan teknis lengkap (*arsitektur 3 lapis, skema PostgreSQL, daftar MCP Tools, Skills, `config.yaml`, & alur teknis pipeline*), silakan merujuk ke [02_SYSTEM_ARCHITECTURE_DESIGN.md](./02_SYSTEM_ARCHITECTURE_DESIGN.md).

---

## 1. Latar Belakang & Permasalahan Utama

Pada layanan *media monitoring* **Newstent (Newstensity)**, data pemberitaan (*online, print, electronic news*) dan percakapan media sosial diperoleh melalui mesin *crawling*. Berdasarkan pemaparan Analis Senior (studi kasus pengerjaan *Daily Report BRI & BNI*) dan observasi operasional, tim analis menghadapi 4 kelompok tantangan utama dari tahap *cleaning* hingga penyusunan laporan akhir:

### A. Pembersihan Data (*Cleaning*), *Spam*, *Takeout*, & Akurasi *Cutoff*
- **Filter *Spam*, Artikel SEO/Iklan, & *Newswire*:** Data mentah masih bercampur dengan teks sisipan (*"Baca Juga"*, *"Cek Berita Lainnya"*), berita *newswire*, artikel SEO/*evergreen* non-isu (contoh: *"Tabel Angsuran KUR"*, *"Syarat Pengajuan KUR"*, *"Saldo KKS PKH BPNT"*), berita koran berawalan **`"Iklan - ..."`**, serta konten di luar aturan klien (misal **BRI mengecualikan berita iklan/promosi murni**).
- **Kewajiban Penandaan `Takeout` & `Alasan_Spam` di Sheet `News` Terpadu:** Berita *spam*, iklan, atau *newswire* tidak boleh dihapus tanpa jejak dan **tetap berada di dalam sheet `News` (Clean)** bersama baris `Keep`, dilengkapi kolom **`Status_Takeout`** dan **`Alasan_Spam`** agar analis mudah memvalidasi saat QC (sementara seluruh angka *Pivot* tetap **hanya menghitung baris `Keep`**).
- **Sinkronisasi *Takeout* Isu Negatif Sensitif hingga *Monthly Report*:** Berita negatif sensitif yang di-*takeout* / di-*takedown* (atau tautannya menjadi *404/invalid*) **wajib dicatat dan disinkronkan secara berkelanjutan hingga ke *Monthly Report*** agar tidak kembali terhitung pada rekap bulanan.
- **Pemisahan `Date`/`Time`, Filter *Cutoff* Jam, & Jam *Default* `00:00`:** Data mentah menggabungkan tanggal dan jam dalam 1 kolom `Date` dan kerap mencakup berita yang melewati batas *cutoff* laporan (misal *cutoff* pukul `15.00 WIB`). Selain itu, berita tanpa jam tayang otomatis bernilai *default* **`00:00`** yang harus ditandai (`Flag_Cutoff_00`) untuk validasi *cutoff*.
- **Duplikasi Artikel & Peran Kolom `ID`:** Karena `ID` hasil *crawling* Newstensity pada dasarnya sudah unik per baris (berperan sebagai *Primary Key* relasi `Statements`, pengunci data asli, dan sinkronisasi bulanan), duplikasi artikel dalam 1 file mentah dideteksi melalui **`Normalized URL`** yang sama atau **kesamaan `Title` $\ge 90\%$ AND `Content` $\ge 90\%$ pada `Media Name` yang sama** (volume maksimal **800 baris** per file).

### B. Standardisasi *Newstrend*, Sentimen, & Atribut Media
- **Keterbatasan *Djirolu* & ChatGPT Web:** Saat ini proses *Sentiment Correction* dan *Newstrend* dibantu oleh **Djirolu** (web internal Binokular berbasis DeepSeek) yang kerap lambat dan memiliki *low token limit*, maupun **ChatGPT Web** yang sering terkena *hit limit* setelah 2 klien.
- **Standarisasi Input pada `.xls with Statements`:** Analis distandardisasi mengunduh **`Spreadsheet (.xls with Statements)`** karena tetap memiliki kolom `Newstrends` di sheet `News` sekaligus menyediakan **sheet `Statements` terpisah** (`Report id`, `Name`, `Position`, `Quote`) yang memangkas sebagian besar pekerjaan ekstraksi *Spokesperson*.
- **Aturan Kalimat Aktif *Newstrend* & Konsistensi Isu Negatif:**
  - *Newstrend* dievaluasi ulang dari isi `Content` & `Title`, berbentuk **kalimat aktif** dengan batas maksimal kata per klien, dan mencerminkan sentimen (contoh: negatif diawali **`"Kasus ..."`**, netral diawali **`"Tanggapan ..."`**).
  - Isu bersentimen negatif yang berulang di hari berikutnya **wajib konsisten** sentimen dan penamaan topiknya.
- **Atribut Media Detail, *Custom Tier* Klien, & Cek Link Klien:**
  - Membedakan **`Content_Type`** (**Rilis** vs. **Organik**) dan **`Media Type Detail`** (**Newswire**, **Media Bazar**, **Organik**).
  - Mendukung ***Custom Media Tier* per klien** (contoh: **`TIER BNI`** di mana `beritasatu.com` bernilai Tier 2 meski di standar Binokular Tier 1) dengan *fallback* otomatis ke kolom `Tier` bawaan raw data Newstensity.
  - Mencocokkan daftar tautan kiriman klien (**`Req Upload`** & **`Takedown`**) secara otomatis terhadap data *crawling*.

### C. Beban Kerja *Spokesperson*, Variasi *Pivot* & *Chart*, serta Kurasi Kompetitor
- **Pencarian 3-Tingkat *Spokesperson* & Jabatan (`Statements` $\rightarrow$ `Content` $\rightarrow$ `0`) + Anti-Duplikat:** Untuk berita **Rilis**, kolom `Spokesperson` dan `Jabatan` wajib masuk *Pivot*. Pencarian manual ke isi `Content` ketika `Statements` kosong sangat menyita waktu. Selain itu, `Statements` dan rekap *Spokesperson* wajib bebas duplikasi **`ID`** maupun **`Name`**.
- **Variasi *Pivot*, Bentuk *Chart*, & *Custom Columns* per Klien:** Tiap klien memiliki permintaan tabel *Pivot*, jenis grafik (*Bar, Stacked Bar, Pie, Donut, Line*), dan kolom tambahan khusus (***Custom Columns*** seperti `Kluster`, `Paid_Earned`) yang berbeda-beda.
- **Kurasi Berita Kompetitor:** Memilih **2–3 berita Positif dan Negatif** per kompetitor berdasarkan **POV kompetitor tersebut** dengan prioritas **`Media Tier`** tertinggi.

### D. Tekanan *Deadline*, Tiga Output Utama, & Standar Presentasi Eksekutif
- **Tekanan *Deadline* 09.00 WIB (Multi-Klien):** Menyelesaikan laporan pagi untuk 3+ klien sekaligus, di samping jenis laporan **`Daily`**, **`Weekly`**, **`Monthly`**, **`Ad-hoc`**, dan **`Crisis`**.
- **Tiga Output Utama (*Triple Deliverables*):**
  1. **Excel *Raw Data Cleaned* & *Pivot* (`.xlsx`):** Sheet `News` terpadu (`Keep` + `Takeout`), sheet `Statements` bebas duplikat, dan sheet `Pivot` + *Native Chart* dinamis (hanya menghitung `Keep`, bebas error `#REF!`).
  2. **Laporan Visual (`.pptx` / `.pdf`):** Mendukung **Mode Template Klien** (cepat, mengikuti template baku klien) maupun **Mode *Consulting Deck*** (gaya presentasi eksekutif ber-*Action Title* & tervalidasi *Deck Checker* / *Visual QA*), dengan pasangan **`Nama Media` $\leftrightarrow$ `URL` 100% akurat tanpa halusinasi AI**.
  3. **Teks *Wording* Pengantar Email:** Ringkasan terstruktur yang 100% sinkron angkanya dengan Excel & PPTX.

---

## 2. Alur Kerja Operasional Saat Ini (*As-Is Workflow*)

```mermaid
flowchart TD
    subgraph Hulu_Manual["Hulu: Sementara Tetap Manual oleh Analis"]
        A["Tahap 1: Setup Topik & Cutoff di Dashboard<br/>(Menu My Topics: Logika AND, OR, NOT & Range Waktu)"] --> B["Tahap 2: Request & Unduh Raw Data Manual<br/>(Menu Reporting: Wajib Pilih .xls with Statements)"]
    end

    subgraph Hilir_Manual["Hilir: Beban Manual Analis Saat Ini"]
        B --> C["Tahap 3: Cleaning, Takeout, & Cek Atribut Media<br/>(Filter Iklan/Newswire, Cek Jam 00:00, VLOOKUP Custom Tier/Hypestat, Cek Req Upload/Takedown)"]
        C --> D["Tahap 4: Sentimen, Newstrend, & Spokesperson<br/>(Via Djirolu/ChatGPT -> Rawan Hit Limit; Cek Manual Statements -> Content -> Isi '0'; Custom Columns)"]
        D --> E["Tahap 5: Penyusunan Pivot Table, Chart, & Kurasi Kompetitor<br/>(Manual per Klien di Excel)"]
        E --> F["Tahap 6: Penyusunan 3 Output Akhir Manual<br/>(Excel Cleaned + Copy-Paste Template PPTX/PDF + Tulis Wording Email & Sync Takeout Bulanan)"]
    end
```

### Kendala Utama (*Bottlenecks*):
1. **Djirolu lambat & *low token limit***, sementara **ChatGPT Web kena *hit limit*** setelah 2 klien dan sering salah memasangkan `Nama Media` dengan `URL` jika disuruh menyusun tabel/slide langsung.
2. **Pencarian *Spokesperson* berita rilis (`Statements` $\rightarrow$ `Content` $\rightarrow$ `0`)** adalah pekerjaan manual yang paling menguras waktu.
3. **Standardisasi *Newstrend*, *Custom Columns*, variasi Pivot/Chart per klien, dan sinkronisasi *Takeout* bulanan** sangat rawan terlewat di bawah tekanan *deadline* 09.00 WIB.

---

## 3. Alur Kerja Target v2 (*To-Be Workflow*: Hermes Agent + MCP Tools + Excel-in-the-Loop QC)

Pada arsitektur **v2**, seluruh interaksi analis diserahkan ke **Hermes Agent** (melalui **Dashboard/CLI Hermes** maupun **Telegram / WhatsApp / Slack**), sementara seluruh pengolahan data berat tetap dieksekusi secara deterministik oleh **Newstent MCP Server (`src/`)**. Untuk verifikasi 800 baris yang nyaman, sistem menggunakan pola ***Excel-in-the-Loop QC***:

```mermaid
flowchart TD
    M1["1. Analis Unduh Raw Excel<br/>(Manual di Dashboard: .xls with Statements)"] --> H1["2. Kirim File & Perintah ke Hermes Agent<br/>(Via Dashboard Hermes / Telegram / WA / Slack:<br/>'Proses Daily BNI cutoff 15.00')"]
    H1 --> T1["3. Hermes Panggil MCP Tools Deterministik<br/>- Cleaning, Cutoff, Custom Tier, Newswire, Takedown Sync<br/>- 3-Pass AI (Sentimen, Newstrend, Spokesperson 3-Tingkat, Custom Columns)"]
    T1 --> QC["4. Human-in-the-Loop QC (Excel-in-the-Loop)<br/>Hermes kirim ringkasan anomali (00:00, Takeout, Spokesperson=0)<br/>+ file draft_qc.xlsx -> Analis edit cepat di Microsoft Excel & kirim balik"]
    QC --> T2["5. Hermes Sync QC & Generate 3 Output Final<br/>- Sync koreksi analis ke PostgreSQL (human_qc cache & takeout_registry)<br/>- Auto-Pivot & Chart Dinamis sesuai pivot_config klien<br/>- Generate Excel Final + PPTX (Template / Consulting Deck) + Wording<br/>- Jalankan Deck Checker (overflow/placeholder) & opsional Visual QA"]
    T2 --> Done["6. Analis Terima 3 Deliverable Siap Kirim (< 09.00 WIB)<br/>Excel (.xlsx) + Report (.pptx/.pdf) + Teks Wording di Chat/Dashboard"]
```

### Keunggulan Utama Pendekatan v2 untuk Tim Analis:
1. **Interaksi Alami & Multi-Channel (Tanpa Maintain Web UI Sendiri):** Analis cukup mengirim file `.xls` dan instruksi bahasa Indonesia lewat Dashboard Hermes, Telegram, WA, atau Slack—baik untuk proses rutin maupun permintaan mendadak (*ubah config klien, tambah pivot/chart, atau revisi slide tertentu*).
2. **QC Nyaman di Microsoft Excel (*Excel-in-the-Loop*):** Alih-alih mengedit 800 baris di chat, Hermes mengirimkan `draft_qc.xlsx` (lengkap dengan *highlight* kuning jam `00:00`, abu-abu `Takeout`, dan filter `Spokesperson = 0`). Koreksi analis di Excel otomatis disinkronkan ke database PostgreSQL agar tidak pernah terulang di *Weekly/Monthly Report*.
3. **Kualitas Slide Level Konsultan + Anti-Halusinasi URL:** Menggabungkan *Rulebook* gaya konsultan (*Action Title*, konsistensi istilah, *Deck Checker* otomatis) dengan penguncian 100% pasangan `Nama Media` ↔ `URL` oleh Python.

---

## 4. Ringkasan Kebutuhan Fungsional (*FR*) & Non-Fungsional (*NFR*)

### A. Kebutuhan Fungsional (*Functional Requirements*)
- **FR-01 — Input `.xls with Statements`, Jenis Laporan, & Profil Klien (`config.yaml`):**
  - Mendukung jenis laporan (`report_type`): **`daily`**, **`weekly`**, **`monthly`**, **`adhoc`**, dan **`crisis`**.
  - Profil klien (`clients/<client_id>/config.yaml`) menyimpan aturan *takeout/iklan*, format kalimat aktif *Newstrend*, **Custom Columns** (`custom_columns`), **Konfigurasi Pivot & Bentuk Chart (`pivot_config`)**, *Sentiment/Newstrend Brief*, daftar kompetitor, dan *template* output.
- **FR-02 — Pre-Cleaning Deterministik, *Cutoff*, *Custom Tier*, & Sinkronisasi *Takeout*:**
  - Deduplikasi 3 lapis (*Normalized URL*, *Same-Media Title+Content ≥ 90%*, *Cross-Media Token-Saving Grouping*).
  - Pemisahan `Date`/`Time`, filter *cutoff* otomatis, dan penandaan jam default `00:00` (`Flag_Cutoff_00`).
  - Lookup *Custom Media Tier* per klien (`client_media_tier`, fallback ke `Tier` bawaan `.xls`), deteksi *Newswire/Media Bazar*, cek silang daftar link klien (`Req Upload` & `Takedown`), dan sinkronisasi permanen ke `takeout_registry`.
- **FR-03 — AI Semantic Processing, 3-Tingkat *Spokesperson*, & Anti-Duplikat:**
  - Koreksi sentimen berbasis POV klien/kompetitor + memori isu negatif (`negative_issue_memory`).
  - Standardisasi `Newstrends` kalimat aktif (umumnya berawalan `"Kasus..."` / `"Tanggapan..."`) + `Nama_Isu` + `Content_Type` (*Rilis vs. Organik*) + pengisian *Custom Columns*.
  - Ekstraksi 3-tingkat *Spokesperson & Jabatan* (`Statements` $\rightarrow$ `Content` $\rightarrow$ `0`) dengan **deduplikasi ketat `ID` dan `Name`** pada `Statements` serta rekap *Spokesperson*.
- **FR-04 — *Excel-in-the-Loop QC* & Proteksi Koreksi Analis (`human_qc`):**
  - Menghasilkan `draft_qc.xlsx` setelah tahap AI, lalu menyediakan mekanisme *re-ingest* (`apply_qc_from_excel`) yang menyinkronkan koreksi manual analis ke `ai_batch_cache` (`"source": "human_qc"`), `takeout_registry`, dan `negative_issue_memory` sehingga koreksi analis selalu menang atas hasil AI lama.
- **FR-05 — Auto-Pivot Dinamis (`pivot_config`), Kurasi Kompetitor, & 3 Output Klien:**
  - Seluruh angka Pivot & grafik dihitung 100% di Python **hanya dari baris `Status_Takeout == "Keep"`** sesuai `pivot_config` (`row_field`, `col_field`, `metric`, `top_n`, `chart_type`: `none`/`bar`/`horizontal_bar`/`stacked_bar`/`pie`/`donut`/`line`).
  - **Excel Final (`.xlsx`):** 1 sheet `News` terpadu (`Keep` + `Takeout` ber-*highlight* abu-abu + AutoFilter), sheet `Statements` bebas duplikat, dan sheet `Pivot` ber-rumus `COUNTIFS`/`SUMIFS` + *Native Chart*.
  - **Report Visual (`.pptx` / `.pdf`):** Mode *Template Klien* dan Mode *Consulting Deck* (ber-*Action Title* + validasi `check_pptx_deck` + opsional *Visual QA*), dengan 0% *mismatch* `Nama Media` ↔ `URL`.
  - **Teks *Wording*:** Dihasilkan dari sumber data yang sama persis dengan PPTX.
- **FR-06 — Antarmuka Hermes Agent & MCP Server:**
  - Analis berinteraksi penuh melalui Hermes Agent (Dashboard/CLI/Telegram/WA/Slack) yang terhubung ke *Newstent MCP Server* dan *Skills* (`SKILL.md`), dengan kewajiban konfirmasi (*Approval Gate*) sebelum mengubah `config.yaml` permanen atau melakukan *bulk delete/takeout*.

### B. Kebutuhan Non-Fungsional (*NFR*)
| Kode | Kategori | Spesifikasi Kebutuhan |
| :--- | :--- | :--- |
| **NFR-01** | **Performance & SLA** | Pemrosesan 1 klien (hingga 800 baris) pada jalur *Daily* selesai dalam **$< 3\text{–}5$ menit** (Mode *Consulting Deck + Visual QA*: **$< 5\text{–}8$ menit**). |
| **NFR-02** | **Hardware Footprint** | Berjalan pada laptop/PC kerja (Windows via WSL2/Docker atau Linux/macOS, RAM 8–16 GB, tanpa kebutuhan GPU lokal). |
| **NFR-03** | **Zero Media-URL Mismatch** | Pasangan `ID`, `Judul`, `Media Name`, dan `Page/URL` pada seluruh output wajib 100% diambil oleh Python dari data asli. |
| **NFR-04** | **Cross-Period Consistency** | Status `Takeout`, koreksi manual QC (`human_qc`), dan sentimen isu negatif wajib konsisten dari *Daily* hingga *Weekly* dan *Monthly Report*. |

---

## 5. Ruang Lingkup (*Scope*), KPI Kelulusan, & Estimasi Biaya

### A. *In-Scope v2* vs. *Out-of-Scope v2*
| *In-Scope v2* | *Out-of-Scope v2* |
| :--- | :--- |
| - Interface penuh melalui **Hermes Agent** (Dashboard/CLI/Telegram/WA/Slack) + *Newstent MCP Server* + *Skills*.<br>- Seluruh pipeline deterministik `src/`: *Cleaning*, *Cutoff* & jam `00:00`, *Custom Tier*, *Newswire/Takedown Sync*, 3-Pass AI, 3-Tingkat *Spokesperson* (anti-duplikat `ID`/`Name`), *Custom Columns*, *Excel-in-the-Loop QC*.<br>- Auto-Pivot & Chart dinamis (`pivot_config`), kurasi 2–3 berita kompetitor, serta 3 Output Utama (Excel Unified `News`, PPTX Template / *Consulting Deck* + `check_pptx_deck`, & Teks *Wording*). | - *Create Topic* (`AND/OR/NOT`) & *Request/Download* `.xls` di dashboard Newstensity (sementara tetap manual oleh analis).<br>- *Auto-Send* email langsung ke klien (*Push Mail* — analis tetap melakukan kirim akhir setelah *review*).<br>- Pengembangan Web UI kustom Next.js/FastAPI (telah diarsipkan di branch `archive/v1-webui`). |

### B. Target KPI & Efisiensi Biaya Operasional AI
| Aspek Operasional | Kondisi Manual (+ Djirolu / ChatGPT Web) | Target Sistem v2 (KPI) |
| :--- | :--- | :--- |
| **Kecepatan & Bebas *Hit Limit*** | Rawan *hit limit* setelah 2 klien; cek *Spokesperson* & *Pivot* manual menyita waktu. | 800 baris selesai **$< 5$ menit** (*Daily*), 0% selisih angka *Pivot*, 0% *mismatch* Media–URL. |
| **Akurasi QC & Konsistensi Bulanan** | Rawan salah tarik/bocor saat *Monthly Report*; koreksi manual harus diulang. | 100% *Newswire* & `takeout_registry` tersaring otomatis; 100% koreksi QC Excel tersimpan (`human_qc`). |
| **Estimasi Biaya Operasional AI** *(Tarif Resmi `DeepSeek-Flash`)* | Langganan tetap ~Rp 330.000/akun/bulan (ChatGPT Plus) dan tetap kena *hit limit*. | **Jalur *Batch* Data (800 baris):** **~Rp 335/laporan** (*Off-Peak*, < 08.00 WIB & *Weekend*, diskon 50%) atau **~Rp 665/laporan** (*Peak*, 08.00–09.00 WIB)—sekitar **Rp 40.000 – Rp 88.000/bulan** untuk 90+ laporan.<br>*(Catatan: Penggunaan Agent loop Hermes + Mode Consulting Deck / Visual QA menambah biaya interaksi sesuai model orchestrator yang dipilih, namun tetap jauh di bawah biaya langganan multi-akun).* |
