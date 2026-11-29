import json

import pandas as pd
import pytest
from sqlalchemy import create_engine, insert, select
from sqlalchemy.orm import Session

from app.db import load_universe
from app.modules.companies.models import Company, FinancialFeature
from app.modules.inference.loader import load_model
from app.modules.scores.models import Score


def test_read_universe_imports_annual_reported_values(tmp_path, model_file):
    pytest.importorskip("pyarrow")
    statements = {
        "balance_sheet": [
            ("AAA", 2023, "HNX", "bs_lai_chua_phan_phoi", -12),
            ("AAA", 2023, "HNX", "bs_lnst_chua_phan_phoi_ky_nay", 40),
            ("AAA", 2023, "HNX", "bs_tai_san_ngan_han", 45),
            ("AAA", 2023, "HNX", "bs_no_ngan_han", 50),
            ("AAA", 2023, "HNX", "bs_no_dai_han", 30),
            ("AAA", 2023, "HNX", "bs_hang_ton_kho_rong_746c904f", 18),
            ("AAA", 2023, "HNX", "bs_hang_ton_kho_rong_fd969671", 17),
            ("AAA", 2024, "HSX", "bs_tong_tai_san", 100),
            ("AAA", 2024, "HSX", "bs_lnst_chua_phan_phoi_ky_nay", 20),
            ("AAA", 2024, "HSX", "bs_tien_va_tuong_duong_tien", 0),
            ("SEC", 2024, "HNX", "bs_tong_cong_tai_san", 300),
            ("SEC", 2024, "HNX", "bs_loi_nhuan_chua_phan_phoi", 25),
            ("BANK", 2024, "HSX", "bs_tong_no_phai_tra", 80),
            ("BANK", 2024, "HSX", "bs_von_chu_so_huu_6cda78ae", 40),
            ("INS", 2024, "HSX", "bs_loi_nhuan_sau_thue_chua_phan_phoi", 7),
        ],
        "income_statement": [
            ("AAA", 2023, "HNX", "is_doanh_so_thuan", 55),
            ("AAA", 2023, "HNX", "is_trong_do_chi_phi_lai_vay", 0),
            ("AAA", 2023, "HNX", "is_gia_von_hang_ban", -36),
            ("AAA", 2023, "HNX", "is_lai_gop", 19),
            ("AAA", 2023, "HNX", "is_ebit", -6),
            ("AAA", 2023, "HNX", "is_lai_lo_thuan_sau_thue", -3),
            ("AAA", 2024, "HSX", "is_ebit", float("inf")),
            ("AAA", 2024, "HSX", "is_lai_lo_rong_truoc_thue", 150),
            ("AAA", 2024, "HSX", "is_trong_do_chi_phi_lai_vay", -5),
            ("SEC", 2024, "HNX", "is_doanh_thu_thuan_ve_hoat_dong_kinh_doanh", 60),
            ("SEC", 2024, "HNX", "is_loi_nhuan_ke_toan_sau_thue", 13),
            ("BANK", 2024, "HSX", "is_thu_nhap_lai_va_cac_khoan_thu_nhap_tuong_tu", 69),
            ("BANK", 2024, "HSX", "is_tong_thu_nhap_hoat_dong", 90),
            ("BANK", 2024, "HSX", "is_loi_nhuan_sau_thue", 4),
            ("INS", 2024, "HSX", "is_doanh_thu_phi_bao_hiem", 25),
            ("INS", 2024, "HSX", "is_doanh_thu_thuan_tu_hoat_dong_kinh_doanh_bao_hiem", 22),
            ("INS", 2024, "HSX", "is_loi_nhuan_sau_thue_thu_nhap_doanh_nghiep", 0),
            ("MIX", 2024, "HSX", "is_doanh_thu_phi_bao_hiem", 17),
            ("MIX", 2024, "HSX", "is_thu_nhap_lai_va_cac_khoan_thu_nhap_tuong_tu", 50),
        ],
        "cash_flow": [
            ("AAA", 2023, "HNX", "cf_luu_chuyen_tien_thuan_tu_cac_hoat_dong_san_xuat_kinh_doanh", 22),
            ("AAA", 2023, "HNX", "cf_luu_chuyen_tien_te_rong_tu_hoat_dong_dau_tu", -12),
            ("AAA", 2023, "HNX", "cf_luu_chuyen_tien_te_tu_hoat_dong_tai_chinh", 0),
            ("AAA", 2023, "HNX", "cf_tien_va_tuong_duong_tien_cuoi_ky", 17),
            ("BANK", 2024, "HSX", "cf_luu_chuyen_tien_thuan_tu_hoat_dong_kinh_doanh_truoc_thue_thu_nhap_dn", 12),
            ("BANK", 2024, "HSX", "cf_luu_chuyen_tien_thuan_tu_hoat_dong_dau_tu", -18),
            ("BANK", 2024, "HSX", "cf_luu_chuyen_tien_tu_hoat_dong_tai_chinh", -20),
            ("SEC", 2024, "HNX", "cf_luu_chuyen_thuan_tu_hoat_dong_kinh_doanh_chung_khoan", -26),
        ],
    }
    for statement, rows in statements.items():
        folder = tmp_path / statement
        folder.mkdir()
        pd.DataFrame(rows, columns=["ticker", "year", "exchange", "item_code", "value"]).to_parquet(
            folder / "test.parquet", index=False,
        )
    scoring_csv = tmp_path / "scoring.csv"
    scoring_csv.write_text("ticker,year,leverage,liquidity\nAAA,2023,0.8,1.0\n", encoding="utf-8")

    universe = load_universe.read_universe(tmp_path, scoring_csv, load_model(model_file))

    assert universe.companies["AAA"] == "HOSE"
    assert universe.features["AAA", 2023] == {
        "leverage": 0.8, "liquidity": 1,
        "reported_ratios": {"current_ratio": 0.9, "net_margin": -3 / 55},
        "reported_financials": {
            "exchange": "HNX", "entity_type": "non_financial", "retained_earnings": -12, "ebit": -6,
            "revenue": 55, "net_income": -3, "current_assets": 45, "current_liabilities": 50,
            "cfo": 22, "cfi": -12, "cff": 0, "long_term_liabilities": 30,
            "cost_of_sales": -36, "gross_profit": 19, "interest_expense": 0, "ending_cash": 17,
        },
    }
    assert universe.features["AAA", 2024] == {
        "total_assets": 100, "reported_ratios": {"cash_to_assets": 0, "interest_to_assets": 0.05}, "reported_financials": {
            "exchange": "HOSE", "entity_type": "unknown", "total_assets": 100, "cash": 0,
            "pretax_income": 150, "interest_expense": -5,
        },
    }
    assert universe.features["SEC", 2024]["reported_financials"] == {
        "exchange": "HNX", "entity_type": "securities", "total_assets": 300, "retained_earnings": 25,
        "revenue": 60, "net_income": 13, "cfo": -26,
    }
    assert universe.features["SEC", 2024]["total_assets"] == 300
    assert universe.features["SEC", 2024]["reported_ratios"]["roa"] == 13 / 300
    assert "roa" not in universe.features["SEC", 2024]
    assert universe.features["BANK", 2024]["reported_financials"] == {
        "exchange": "HOSE", "entity_type": "bank", "liabilities": 80, "equity": 40,
        "net_income": 4, "cfi": -18, "cff": -20,
    }
    assert universe.features["INS", 2024]["reported_financials"] == {
        "exchange": "HOSE", "entity_type": "insurance", "retained_earnings": 7, "revenue": 22, "net_income": 0,
    }
    assert universe.features["MIX", 2024]["reported_financials"] == {
        "exchange": "HOSE", "entity_type": "unknown",
    }
    assert set(universe.scores) == {("AAA", 2023)}


def test_store_universe_updates_reported_values_without_overwriting_scores_or_ratios(monkeypatch, model_file):
    engine = create_engine("sqlite://")
    monkeypatch.setattr(load_universe, "acquire_transaction_lock", lambda _session, _resource: True)
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE companies (id INTEGER PRIMARY KEY, ticker TEXT, exchange TEXT, name TEXT,"
            " created_at DATETIME DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE financial_features (id INTEGER PRIMARY KEY, company_id INTEGER, fiscal_year INTEGER,"
            " feature_data TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP)"
        )
        connection.exec_driver_sql(
            "CREATE TABLE scores (id INTEGER PRIMARY KEY, company_id INTEGER, fiscal_year INTEGER,"
            " score REAL, threshold REAL, prediction BOOLEAN, model_version TEXT, breakdown TEXT,"
            " scored_at DATETIME DEFAULT CURRENT_TIMESTAMP)"
        )
        connection.execute(insert(Company), {"id": 1, "ticker": "AAA", "exchange": "HOSE", "name": "AAA"})
        connection.execute(insert(FinancialFeature), [
            {"company_id": 1, "fiscal_year": 2022, "feature_data": json.dumps({"leverage": 0.85})},
            {
                "company_id": 1, "fiscal_year": 2023,
                "feature_data": json.dumps({"leverage": 0.91, "reported_financials": {"ebit": 120}}),
            },
        ])
        connection.execute(insert(Score), {
            "company_id": 1, "fiscal_year": 2023, "score": 0.75, "threshold": 0.7,
            "prediction": True, "model_version": "test-v1",
        })

    reported = {"exchange": "HNX", "entity_type": "non_financial", "net_income": -5}
    universe = load_universe.Universe(
        {"AAA": "HOSE", "AAM": "HOSE"}, {
            ("AAA", 2022): {"reported_financials": {"exchange": "HNX", "entity_type": "unknown"}},
            ("AAA", 2023): {"leverage": 0.5, "reported_financials": reported},
            ("AAA", 2024): {"reported_financials": {"exchange": "HOSE", "entity_type": "unknown"}},
        }, {("AAA", 2023): 0.31},
    )
    model = load_model(model_file)

    assert load_universe.store_universe(engine, universe, model) == {
        "companies": 1, "financial_features": 1, "enriched_features": 2, "scores": 0,
    }
    assert load_universe.store_universe(engine, universe, model) == {
        "companies": 0, "financial_features": 0, "enriched_features": 0, "scores": 0,
    }
    with Session(engine) as session:
        features = dict(session.execute(select(FinancialFeature.fiscal_year, FinancialFeature.feature_data)).tuples().all())
        assert json.loads(features[2022]) == {
            "leverage": 0.85, "reported_financials": {"exchange": "HNX", "entity_type": "unknown"},
        }
        assert json.loads(features[2023]) == {"leverage": 0.91, "reported_financials": reported}
        assert json.loads(features[2024]) == {
            "reported_financials": {"exchange": "HOSE", "entity_type": "unknown"},
        }
        assert session.scalar(select(Score.score)) == 0.75
        assert session.execute(select(Company.exchange, Company.name).where(Company.ticker == "AAM")).one() == (
            "HOSE", "Công ty Cổ phần Thủy sản Mekong",
        )
    engine.dispose()
