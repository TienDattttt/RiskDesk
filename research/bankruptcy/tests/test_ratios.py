import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import joblib
import numpy as np
import pandas as pd

from app.modules.bankruptcy.schemas import BankruptcyRequest
from app.modules.bankruptcy.service import load_release, predict
from research.bankruptcy.ratios import RATIO_NAMES, USBankruptcyRatioTransformer, compute_us_bankruptcy_ratios
from research.bankruptcy.train import FEATURES
from research.bankruptcy.train_ratios import train_ratios


class RatioModelTest(unittest.TestCase):
    @staticmethod
    def _synthetic_panel() -> pd.DataFrame:
        rng = np.random.default_rng(123)
        rows = []
        # 24 overlapping companies + 12 unseen companies held out until test window 2015..2017
        for idx in range(36):
            unseen_test = idx >= 24
            start_year = 2014 if unseen_test else 2000
            if unseen_test:
                failed = idx >= 33
                last_year = 2016 if failed else 2018
            else:
                failed = idx >= 14
                last_year = (2001 + (idx - 14) * 2) if idx < 22 else (2015 if idx == 22 else 2016)
                if idx >= 22:
                    last_year = 2016 if idx == 22 else 2017
            for year in range(start_year, last_year + 1):
                stressed = failed and year >= last_year - 1
                scale = float(10.0 ** ((idx % 4) + 1))
                ta = scale * (100.0 + rng.uniform(0.0, 20.0))
                tl = scale * (92.0 if stressed else 42.0)
                ca = scale * (20.0 if stressed else 55.0)
                cl = scale * (38.0 if stressed else 20.0)
                inv = scale * (5.0 if stressed else 12.0)
                ebit = scale * (-12.0 if stressed else 18.0)
                ni = scale * (-18.0 if stressed else 12.0)
                re = scale * (-25.0 if stressed else 35.0)
                mv = scale * (10.0 if stressed else 120.0)
                sales = scale * (50.0 if stressed else 110.0)
                rows.append({
                    "company_name": f"us-co-{idx:02d}",
                    "year": year,
                    "status_label": "failed" if failed else "alive",
                    "X1": ca,
                    "X2": sales * 0.65,
                    "X3": scale * 4.0,
                    "X4": ebit + scale * 4.0,
                    "X5": inv,
                    "X6": ni,
                    "X7": scale * 15.0,
                    "X8": mv,
                    "X9": sales,
                    "X10": ta,
                    "X11": max(0.0, tl - cl),
                    "X12": ebit,
                    "X13": sales * 0.35,
                    "X14": cl,
                    "X15": re,
                    "X16": sales,
                    "X17": tl,
                    "X18": sales * 0.85,
                })
        return pd.DataFrame(rows)

    def test_collinear_columns_do_not_change_ratios(self):
        df = self._synthetic_panel().iloc[:5].copy()
        base = compute_us_bankruptcy_ratios(df[FEATURES])
        perturbed = df[FEATURES].copy()
        for col in ("X4", "X13", "X16", "X18"):
            perturbed[col] = perturbed[col] * 999.0 + 12345.0
        np.testing.assert_allclose(compute_us_bankruptcy_ratios(perturbed), base, rtol=0, atol=0)
        self.assertEqual(len(RATIO_NAMES), 18)

    def test_scale_invariance_and_compatible_v2_bundle(self):
        panel = self._synthetic_panel()
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "us_panel.csv"
            output = Path(tmp) / "v2_release"
            panel.to_csv(source, index=False)
            train_ratios(source, output, expected_hash=hashlib.sha256(source.read_bytes()).hexdigest())

            # Verify manifest and runtime compatibility via app.modules.bankruptcy.service.load_release
            release = load_release(output)
            self.assertTrue(release.metadata["calibrated"])
            self.assertTrue(release.metadata["scale_invariant"])
            comparison = json.loads((output / "comparison.json").read_text(encoding="utf-8"))
            self.assertIn("altman_z_1968", comparison)
            self.assertIn("raw_v1_baseline", comparison)
            self.assertIsNotNone(comparison["us_bankruptcy_ratio_v2"]["unseen_companies"]["metrics"])

            bundle = joblib.load(output / "model.joblib")
            pipeline = bundle["pipeline"]
            sample_row = panel.loc[panel["year"] == 2015, FEATURES].iloc[:1].copy()
            base_pred = float(pipeline.predict_proba(sample_row)[0, 1])

            for k in (0.001, 1.0, 25.0, 1000.0, 25e9):
                scaled = sample_row * k
                scaled_pred = float(pipeline.predict_proba(scaled)[0, 1])
                self.assertLess(abs(scaled_pred - base_pred), 1e-12, f"Scale invariance violated for k={k}")

            # Also verify service predict() works cleanly on v2 bundle
            req = BankruptcyRequest(
                features={col: float(sample_row.iloc[0][col]) for col in FEATURES},
                report_year=2015,
                market="US",
                input_unit="dataset_native",
            )
            res = predict(release, req)
            self.assertAlmostEqual(res.score, base_pred, places=12)
            self.assertEqual(res.altman_z_1968.status, "ok")


if __name__ == "__main__":
    unittest.main()
