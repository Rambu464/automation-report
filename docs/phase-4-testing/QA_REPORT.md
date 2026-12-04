# Phase 4 — Testing & Quality Assurance Report (Newstent)

> **Konteks Dokumen:** Laporan pengujian, *Defect Log*, hasil *regression test*, dan verifikasi *Acceptance Criteria* untuk **Phase 4: Testing & Quality Control (QA)** proyek **Newstent — Analyst Workflow Automation Tool**, mengacu pada [SRS.md](../phase-1-requirements/SRS.md) Bab 6B.

---

## 1. Ringkasan Eksekusi QA (Putaran 1 — Pre-Cleaning & Regression)

| Area Pengujian | Baseline Awal | Hasil Setelah Perbaikan | Status |
| :--- | :--- | :--- | :---: |
| **Automated Unit & Integration Suite (`pytest`)** | 6 passed, **10 failed** (ketergantungan folder live `clients/`) | **21 / 21 passed** (`18.54s`) dengan *isolated fixtures* di `tests/fixtures/clients/` | ✅ Verified |
| **Pre-Cleaning QC — Dataset Riil PlayStation (284 baris)** | 176 Keep / 108 Takeout, 63 flag `00:00`, 0 `Aggregator` tersisa, 1 `Cluster_ID` kosong | **0.75 detik**, 176 Keep / 108 Takeout, **0 false `00:00` flag**, **19/19 `Aggregator` terjaga**, **0 `Cluster_ID` kosong**, `AI_REPS` turun `168 → 167` | ✅ Verified |
| **Phase 4 Defect Regression Suite (`tests/test_phase4_qa.py`)** | Belum ada | **6 / 6 passed** (QA-D01 s.d. QA-D05, QA-D07 + `DELETE /api/clients/{id}`) | ✅ Verified |
| **Full 3-Pass AI + Triple Deliverables QA (PlayStation Live Run)** | Belum dijalankan | **TC-AI-01 s.d. TC-AI-06 LULUS** — 158 Keep / 126 Takeout, 0 sel blank, 0 `#REF!`, 0% selisih Pivot, `TIER PLAYSTATION` hilang | ✅ Verified |

---

## 2. Defect Log (Temuan & Resolusi Phase 4)

| ID | Severity | Komponen | Deskripsi Defect | Resolusi & Verifikasi | Status |
| :--- | :---: | :--- | :--- | :--- | :---: |
| **QA-D01** | High | `src/cleaning/cutoff.py`, `src/cleaning/pipeline.py` | Over-flagging `CEK_CUTOFF_00:00`: menandai seluruh baris berjam `00:00` di tanggal sebelum hari cutoff & baris `Takeout` (63 baris di PlayStation). | Hanya flag `00:00` pada tanggal `>= cutoff_ts.date()` yang berstatus `Keep`, dan bersihkan flag pada baris `Takeout`. PlayStation: `63 → 0` *noise flag*. | ✅ Fixed & Verified |
| **QA-D02** | High | `src/cleaning/media_lookup.py` | Label `Media Type Detail = Aggregator` dari raw Excel (19 baris: `msn.com`, `viv.co.id`, `mediakompeten.co.id`, dll.) tertimpa menjadi `Organik`/`Pers Online` oleh `media_master_hypestat`. | Mempertahankan tag eksplisit `Newswire` / `Media Bazar` / `Aggregator` agar default generik master tidak menimpa raw `Aggregator`. PlayStation: `19/19 Aggregator` terjaga. | ✅ Fixed & Verified |
| **QA-D03** | Medium | `src/cleaning/deduplicator.py` | Baris `Keep` dengan `Content` kosong/pendek (`observer.com`) tidak mendapat `Cluster_ID` (`""`). | Tetap menetapkan singleton `CL-XXXX` (`Is_Cluster_Rep = True`) untuk baris `Keep` berkonten pendek/kosong tanpa memasukkannya ke pool fuzzy matching. PlayStation: `0` kosong. | ✅ Fixed & Verified |
| **QA-D04** | Medium | `src/cleaning/deduplicator.py` | Artikel sindikasi/aggregator lintas media dengan judul 100% identik gagal masuk 1 `Cluster_ID` karena perbedaan panjang potongan konten. | Menambahkan aturan cross-media Layer 3: `title_sim >= 95%` (panjang `>= 25`) AND `partial_ratio(content) >= 75%` masuk 1 `Cluster_ID`. PlayStation: multi-cluster `7 → 8`, `AI_REPS 168 → 167`. | ✅ Fixed & Verified |
| **QA-D05** | Medium | `src/cleaning/sanitizer.py` | Pola *crawling noise* lolos ke `Content_Clean`: `Baca juga` tanpa `:`, `Google Advertisement Below`, `Klik untuk baca: https://...`, dan raw JSON-LD `schema.org`. | Memperluas `DEFAULT_NOISE_PATTERNS` dan menggabungkan (*merge*) pola kustom klien dengan default (tidak menimpa default). | ✅ Fixed & Verified |
| **QA-D06** | High | `tests/test_sprint1..4` | 10/16 test gagal ketika klien default `bri`/`bni` dihapus dari folder live `clients/`. | Memisahkan *isolated test fixtures* di `tests/fixtures/clients/{bri,bni}/config.yaml` dan mengarahkan seluruh unit test ke sana. Hasil: **22/22 passed**. | ✅ Fixed & Verified |
| **QA-D07** | Medium | `src/cleaning/media_lookup.py`, `backend/main.py`, `backend/jobs.py`, `src/generators/excel_generator.py`, `ClientsGrid.tsx` | Kolom `TIER PLAYSTATION` tetap dibuat & ditampilkan di Pre-Clean/Excel meskipun klien belum pernah meng-import Custom Media Tier (0 override di DB). | Hanya membuat kolom `TIER <KLIEN>` jika `custom_tier.enabled` **dan** ada data override di DB; default `custom_tier_enabled=false` untuk klien baru dan aktif otomatis saat import Custom Media Tier. | ✅ Fixed & Verified |

---

## 3. Catatan QC Raw Data Klien PlayStation (Non-AI)
- **Dataset:** `data/jobs/b1c21887982b/raw/playstation_1_20261117.213914.845741142.xlsx` (284 baris, `2026-11-10` s.d. `2026-11-17`, cutoff `2026-11-17 15:00`).
- **Akurasi Takeout (108 baris):** 0 *false positive* (103 Newswire valid, 3 Lewat Jam Cutoff valid, 2 Duplikat Media Sama valid).
- **Rekomendasi Konfigurasi Klien (`clients/playstation/config.yaml`) sebelum Run AI:**
  1. Tambahkan `regex_spam_patterns` untuk pola SEO non-relevan yang terdeteksi di raw data (misal `kode\s+redeem`, `harga\s+hp\s+vivo`, atau subdomain `shopping.tribunnews.com`).
  2. Isi `sentiment_brief` PlayStation agar AI Pass 1 tahu apakah berita multi-platform (misal *GTA 6* yang hanya menyebut PS5 sekilas) tetap di-`Keep` atau di-`Takeout`.
  3. Putuskan apakah 56 berita **Internasional** (berbahasa Inggris) tetap dimasukkan ke laporan PlayStation atau difokuskan ke media Indonesia saja.
  4. Opsional: import Custom Media Tier PlayStation jika ingin memberi tier khusus pada 10 baris `Keep` yang `Media Tier`-nya kosong dari Newstensity (`msn.com`, `viv.co.id`, `shopping.tribunnews.com`, `pagaralampos.bacakoran.co`).

---

## 4. Hasil Pengujian Putaran 2 — 3-Pass AI Engine & Triple Deliverables (PlayStation Live Run)

- **Job ID:** `b1c21887982b` (`Playstation 10-17 November`, 284 raw → **158 Keep** / **126 Takeout**, `status: completed`)
- **AI Cache & Memory:** `167` entri tersimpan di `ai_batch_cache`; `12` isu negatif tersimpan di `negative_issue_memory`.

| Test Case | Hasil Audit Aktual | Status |
| :--- | :--- | :---: |
| **TC-AI-01 (Pipeline & Cache)** | 3-Pass AI selesai penuh (`news.json`, `narrative.json`, `report_payload.json`, `.xlsx`, `.pptx`, `.txt` seluruhnya terbentuk), 167 *cluster reps* ter-cache di SQLite. | ✅ PASS |
| **TC-AI-02 (Akurasi Takeout AI)** | AI berhasil men-`Takeout` **18 artikel off-topic tambahan** termasuk 2 `shopping.tribunnews.com` (HP vivo & Rupiah/IHSG), 2 *Kode Redeem Genshin Impact*, *Media gathering Biznet*, berita kriminal, TV LG OLED, dll., lengkap dengan `Alasan_Spam`. | ✅ PASS |
| **TC-AI-03 (`Newstrends` & Sentimen)** | `0` kosong, **`0` melebihi 12 kata** (maks `12` kata), `88` Newstrend unik. Isu negatif 100% seragam berawalan `"Kasus ..."` (misal `Kasus pembatalan game Fairgames oleh PlayStation` = 8 berita negatif; `Kasus PlayStation Plus tutup aplikasi PC 10 Desember` = 5 berita negatif). | ✅ PASS |
| **TC-AI-04 (Spokesperson 3-Tier)** | **`0` sel blank** pada `Spokesperson` & `Jabatan` di 158 baris `Keep` (19 terisi nama, 139 terisi `"0"`). | ✅ PASS |
| **TC-AI-05 (Cluster Fan-Out)** | **`0 / 7` klaster tidak konsisten** — seluruh klaster multi-media (termasuk 3-baris `CL-0162`) memiliki `Sentiment` dan `Newstrends` 100% seragam. | ✅ PASS |
| **TC-AI-06 (Triple Deliverables)** | Excel `['News', 'Statements', 'Pivot']`: **`0` formula error (`#REF!`/`#VALUE!`/`#NAME?`)**, kolom `TIER PLAYSTATION` tidak muncul (`Media Tier` aktif). PPTX: **7 slide**. Wording: **2.391 karakter**. Sinkronisasi angka `158 Keep` (`Pos: 102`, `Neu: 28`, `Neg: 28`) **0% selisih** lintas `news.json`, `report_payload.json`, Excel, dan Wording. | ✅ PASS |

### Catatan Tuning Opsional (Non-Blocker)
1. **Custom Column `Kluster`:** Karena deskripsi `Kluster` di `config.yaml` masih terbuka tanpa daftar kategori baku, AI menghasilkan variasi label mirip (`PlayStation Hardware` vs `Hardware`, `PlayStation Games` vs `Game`). Disarankan mencantumkan 5–7 daftar kategori eksplisit di deskripsi kolom `Kluster` agar Pivot lebih seragam.
2. **Editorial Check:** 5 berita *"Golkar gelar turnamen esports Piala MBG 2026"* masuk `Keep` (karena menyebut PlayStation/eFootball) — analis dapat menentukan apakah tetap `Keep` atau di-`Takeout` lewat Tabel QC / `sentiment_brief`.

