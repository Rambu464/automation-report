"""Phase 4 QA Regression Test Suite — covers defects QA-D01 through QA-D06 and client lifecycle."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from backend.jobs import JobManager
from backend.main import create_app
from src.cleaning.cutoff import FLAG_CUTOFF_00_VALUE, apply_date_time_and_cutoff
from src.cleaning.deduplicator import apply_three_layer_deduplication
from src.cleaning.media_lookup import enrich_media_attributes
from src.cleaning.sanitizer import sanitize_content_noise
from src.config_loader import load_client_config
from src.db.database import StateDatabase
from src.db.repositories import (
    ClientMediaTierRecord,
    ClientMediaTierRepo,
    MediaMasterRecord,
    MediaMasterRepo,
)
from src.settings import AppSettings

FIXTURE_CLIENTS_DIR = Path("tests/fixtures/clients")


def test_qa_d01_cutoff_00_only_flags_on_or_after_cutoff_date_and_keep() -> None:
    """QA-D01: 00:00 rows prior to cutoff date or already Takeout must NOT get CEK_CUTOFF_00:00."""
    df = pd.DataFrame(
        [
            {"ID": "1", "Date": "2026-11-10 00:00", "Status_Takeout": "Keep", "Alasan_Spam": ""},
            {"ID": "2", "Date": "2026-11-17 00:00", "Status_Takeout": "Keep", "Alasan_Spam": ""},
            {"ID": "3", "Date": "2026-11-17 00:00", "Status_Takeout": "Takeout", "Alasan_Spam": "Takeout - Newswire"},
            {"ID": "4", "Date": "2026-11-17 15:30", "Status_Takeout": "Keep", "Alasan_Spam": ""},
            {"ID": "5", "Date": "2026-11-17 14:00", "Status_Takeout": "Keep", "Alasan_Spam": ""},
        ]
    )

    out = apply_date_time_and_cutoff(df, cutoff_datetime="2026-11-17 15:00").set_index("ID")

    assert out.loc["1", "Flag_Cutoff_00"] == ""  # 7 days before cutoff -> no flag
    assert out.loc["2", "Flag_Cutoff_00"] == FLAG_CUTOFF_00_VALUE  # on cutoff date + 00:00 + Keep -> flagged
    assert out.loc["3", "Flag_Cutoff_00"] == ""  # already Takeout -> no flag
    assert out.loc["4", "Status_Takeout"] == "Takeout"
    assert out.loc["4", "Alasan_Spam"] == "Lewat Jam Cutoff"
    assert out.loc["5", "Status_Takeout"] == "Keep"
    assert out.loc["5", "Flag_Cutoff_00"] == ""


def test_qa_d02_preserve_raw_aggregator_over_generic_master_detail(tmp_path: Path) -> None:
    """QA-D02: Raw 'Aggregator' must not be overwritten by generic 'Organik'/'Pers Online' in media_master."""
    db = StateDatabase(tmp_path / "qa_media.db")
    media_repo = MediaMasterRepo(db)
    media_repo.upsert_many(
        [
            MediaMasterRecord(
                domain="msn.com",
                media_name="msn.com",
                tier_bino="",
                media_type_detail="Organik",
            ),
            MediaMasterRecord(
                domain="mediakompeten.co.id",
                media_name="mediakompeten.co.id",
                tier_bino="Tier 3",
                media_type_detail="Pers Online",
            ),
            MediaMasterRecord(
                domain="prnewswire.com",
                media_name="PR Newswire",
                tier_bino="Tier 3",
                media_type_detail="Newswire",
            ),
        ]
    )
    cfg = load_client_config("bri", clients_dir=FIXTURE_CLIENTS_DIR)
    df = pd.DataFrame(
        [
            {
                "ID": "A1",
                "Page/URL": "https://www.msn.com/id-id/berita/1",
                "Media Name": "msn.com",
                "Media Tier": "",
                "Media Type Detail": "Aggregator",
                "Oplah/Daily Visitor": 0,
                "Status_Takeout": "Keep",
                "Alasan_Spam": "",
            },
            {
                "ID": "A2",
                "Page/URL": "https://mediakompeten.co.id/news/2",
                "Media Name": "mediakompeten.co.id",
                "Media Tier": "Tier 3",
                "Media Type Detail": "Aggregator",
                "Oplah/Daily Visitor": 0,
                "Status_Takeout": "Keep",
                "Alasan_Spam": "",
            },
            {
                "ID": "NW1",
                "Page/URL": "https://www.prnewswire.com/news-releases/3",
                "Media Name": "PR Newswire",
                "Media Tier": "Tier 3",
                "Media Type Detail": "Pers Online",
                "Oplah/Daily Visitor": 0,
                "Status_Takeout": "Keep",
                "Alasan_Spam": "",
            },
        ]
    )

    out = enrich_media_attributes(df, cfg, media_repo, ClientMediaTierRepo(db)).set_index("ID")

    assert out.loc["A1", "Media Type Detail"] == "Aggregator"
    assert out.loc["A2", "Media Type Detail"] == "Aggregator"
    assert out.loc["NW1", "Media Type Detail"] == "Newswire"
    assert out.loc["NW1", "Status_Takeout"] == "Takeout"


def test_qa_d03_and_d04_empty_content_cluster_id_and_identical_title_cross_media_clustering() -> None:
    """QA-D03 & QA-D04: Empty content Keep rows get a singleton Cluster_ID; identical cross-media titles cluster."""
    base_body = (
        "Rockstar Games resmi membuka tahap pre-load untuk Grand Theft Auto VI di konsol PlayStation 5 Pro "
        "dengan ukuran unduhan mencapai 212 GB bagi seluruh pemain yang sudah melakukan pemesanan awal."
    )
    df = pd.DataFrame(
        [
            {
                "ID": "EMPTY-1",
                "Title": "Can Anime Save PlayStation? Sony CEO Plan for 127 Million Accounts",
                "Content_Clean": "",
                "Media Name": "observer.com",
                "Page/URL": "https://observer.com/2026/11/sony-ps/",
                "Status_Takeout": "Keep",
                "Alasan_Spam": "",
                "Flag_Near_Dup": "",
            },
            {
                "ID": "ORIG-1",
                "Title": "GTA 6 Sudah Bisa Diunduh, Begini Cara Pre-Load di PS5 Pro",
                "Content_Clean": base_body + " Simak panduan lengkap langkah instalasi di menu PlayStation Store.",
                "Media Name": "tribunnews.com",
                "Page/URL": "https://www.tribunnews.com/techno/gta-6-preload",
                "Status_Takeout": "Keep",
                "Alasan_Spam": "",
                "Flag_Near_Dup": "",
            },
            {
                "ID": "AGG-1",
                "Title": "GTA 6 sudah bisa diunduh, begini cara pre-load di PS5 Pro",
                "Content_Clean": "JAKARTA — " + base_body,
                "Media Name": "msn.com",
                "Page/URL": "https://www.msn.com/id-id/berita/gta-6-preload",
                "Status_Takeout": "Keep",
                "Alasan_Spam": "",
                "Flag_Near_Dup": "",
            },
        ]
    )

    out = apply_three_layer_deduplication(df).set_index("ID")

    # QA-D03: Empty content Keep row must have non-empty singleton Cluster_ID
    assert out.loc["EMPTY-1", "Cluster_ID"].startswith("CL-")
    assert bool(out.loc["EMPTY-1", "Is_Cluster_Rep"]) is True

    # QA-D04: Identical cross-media headline + high partial content overlap share one Cluster_ID
    assert out.loc["ORIG-1", "Cluster_ID"] == out.loc["AGG-1", "Cluster_ID"]
    assert bool(out.loc["ORIG-1", "Is_Cluster_Rep"]) is True
    assert bool(out.loc["AGG-1", "Is_Cluster_Rep"]) is False
    assert out.loc["AGG-1", "Status_Takeout"] == "Keep"


def test_qa_d05_sanitizer_strips_extended_crawling_noise_and_keeps_custom_patterns() -> None:
    """QA-D05: Extended noise patterns strip Baca juga without colon, Advertisement, URLs, and JSON-LD."""
    df = pd.DataFrame(
        [
            {
                "ID": "N1",
                "Content": (
                    "Sony melaporkan penjualan PS5 menembus 100 juta unit.\n"
                    "Baca juga informasi menarik Gamebrott lainnya terkait GTA atau artikel lainnya.\n"
                    "Klik untuk baca: https://www.medcom.id/teknologi/game/12345\n"
                    "Google Advertisement Below\n"
                    '{"@context":"http://schema.org","@type":"BreadcrumbList","itemListElement":[]}\n'
                    "CUSTOM_FOOTER_LINE"
                ),
            }
        ]
    )

    out = sanitize_content_noise(df, noise_patterns=[r"CUSTOM_FOOTER_LINE"])
    cleaned = out.loc[0, "Content_Clean"]

    assert "Sony melaporkan penjualan PS5 menembus 100 juta unit." in cleaned
    assert "Baca juga informasi" not in cleaned
    assert "Klik untuk baca" not in cleaned
    assert "Google Advertisement" not in cleaned
    assert "schema.org" not in cleaned
    assert "CUSTOM_FOOTER_LINE" not in cleaned


def test_qa_client_delete_removes_config_and_custom_tier_overrides(tmp_path: Path) -> None:
    """Verify DELETE /api/clients/{client_id} cleanly removes folder & SQLite custom tier overrides."""
    clients_dir = tmp_path / "clients"
    (clients_dir / "tempclient").mkdir(parents=True)
    (clients_dir / "tempclient" / "config.yaml").write_text(
        (FIXTURE_CLIENTS_DIR / "bri" / "config.yaml")
        .read_text(encoding="utf-8")
        .replace("client_id: bri", "client_id: tempclient"),
        encoding="utf-8",
    )

    settings = AppSettings(
        data_dir=tmp_path / "data",
        clients_dir=clients_dir,
        sqlite_db_path=tmp_path / "data" / "delete_state.db",
    )
    db = StateDatabase(settings.sqlite_db_path)
    tier_repo = ClientMediaTierRepo(db)
    tier_repo.upsert_many(
        [
            ClientMediaTierRecord(
                client_id="tempclient",
                media_key="kompas.com",
                media_name="kompas.com",
                custom_tier="Tier 1",
            )
        ]
    )
    assert tier_repo.count_for_client("tempclient") == 1

    jm = JobManager(settings=settings, db=db)
    app = create_app(settings=settings, job_manager=jm)
    with TestClient(app) as client:
        resp = client.delete("/api/clients/tempclient")
        assert resp.status_code == 200
        assert not (clients_dir / "tempclient").exists()
        assert tier_repo.count_for_client("tempclient") == 0


def test_qa_d07_no_custom_tier_column_when_client_has_no_tier_data(tmp_path: Path) -> None:
    """QA-D07: Do not emit 'TIER <CLIENT>' column if client has 0 custom tier overrides in DB."""
    db = StateDatabase(tmp_path / "qa_d07.db")
    cfg = load_client_config("bri", clients_dir=FIXTURE_CLIENTS_DIR)
    assert cfg.media_and_spokesperson.custom_tier.enabled is True

    df = pd.DataFrame(
        [
            {
                "ID": "R1",
                "Page/URL": "https://www.kompas.com/tech/ps5",
                "Media Name": "kompas.com",
                "Media Tier": "Tier 1",
                "Media Type Detail": "Pers Online",
                "Oplah/Daily Visitor": 100000,
                "Status_Takeout": "Keep",
                "Alasan_Spam": "",
            }
        ]
    )

    # Without any client_media_tier overrides -> no TIER BRI column created
    out_no_override = enrich_media_attributes(df, cfg, MediaMasterRepo(db), ClientMediaTierRepo(db))
    assert "TIER BRI" not in out_no_override.columns
    assert out_no_override.loc[0, "Media Tier"] == "Tier 1"

    # Once an override is imported -> TIER BRI column IS created
    ClientMediaTierRepo(db).upsert_many(
        [ClientMediaTierRecord(client_id="bri", media_key="kompas.com", media_name="kompas.com", custom_tier="Tier 2")]
    )
    out_with_override = enrich_media_attributes(df, cfg, MediaMasterRepo(db), ClientMediaTierRepo(db))
    assert "TIER BRI" in out_with_override.columns
    assert out_with_override.loc[0, "TIER BRI"] == "Tier 2"
