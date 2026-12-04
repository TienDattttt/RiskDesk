import unittest
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import numpy as np
import pandas as pd
from sklearn.metrics import fbeta_score,precision_score
from research.bankruptcy.train import choose_threshold
from research.bankruptcy import train as training


class TrainingTest(unittest.TestCase):
    def test_train_temporal_embargo_and_complete_checksummed_release(self):
        # Real panel and estimators: one failing cohort per target year, plus
        # 12 surviving companies. Every temporal fold contains both classes.
        rows = []
        for company in range(30):
            last_year = 2018 if company < 12 else 2000 + company - 12
            for year in range(2000, last_year + 1):
                rows.append(dict(company_name=f'company-{company:02}', year=year,
                    status_label='alive' if company < 12 else 'failed',
                    **{f'X{i}': float((company + 1) * i + (year - 2000) * (i % 3 + 1))
                       for i in range(1, 19)}))
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / 'panel.csv'
            output = Path(tmp) / 'release'
            pd.DataFrame(rows).to_csv(source, index=False)
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            # Only the audited-input identity is rebound to this deterministic
            # synthetic CSV; training, splits, serialization and hashes are real.
            with patch.object(training, 'EXPECTED_HASH', digest):
                training.train(source, output)
            manifest = json.loads((output / 'manifest.json').read_text(encoding='utf8'))
            self.assertEqual(set(manifest), {'model.joblib', 'metadata.json', 'feature_contract.json',
                                            'metrics.json', 'examples.json', 'selection.json'})
            for name, expected in manifest.items():
                with self.subTest(file=name):
                    self.assertTrue((output / name).is_file())
                    self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), expected)
            metadata = json.loads((output / 'metadata.json').read_text(encoding='utf8'))
            selection = json.loads((output / 'selection.json').read_text(encoding='utf8'))
            self.assertEqual(metadata['source_sha256'], digest)
            self.assertEqual(metadata['split'], selection['split'])
            self.assertEqual(selection['split'], {
                'train': {'rows': 275, 'companies': 30, 'positives': 11,
                          'target_min': 2001, 'target_max': 2011},
                'validation': {'rows': 35, 'companies': 18, 'positives': 2,
                               'target_min': 2013, 'target_max': 2014},
                'test': {'rows': 42, 'companies': 15, 'positives': 3,
                         'target_min': 2016, 'target_max': 2018},
            })
            # Independently specified boundaries, including embargo targets 2012/2015.
            for split, limits in {'train': (2001, 2011), 'validation': (2013, 2014),
                                  'test': (2016, 2018)}.items():
                self.assertEqual((selection['split'][split]['target_min'],
                                  selection['split'][split]['target_max']), limits)
                self.assertGreater(selection['split'][split]['positives'], 0)
                self.assertLess(selection['split'][split]['positives'], selection['split'][split]['rows'])
            self.assertLess(selection['split']['train']['target_max'],
                            selection['split']['validation']['target_min'] - 1)
            self.assertLess(selection['split']['validation']['target_max'],
                            selection['split']['test']['target_min'] - 1)

    def test_threshold_matches_exhaustive_including_boundaries_and_ties(self):
        y=np.array([0,1,0,1,1,0]); score=np.array([0,.1,.1,.8,1,1])
        expected=max((fbeta_score(y,score>=t,beta=2,zero_division=0),
                      precision_score(y,score>=t,zero_division=0),t) for t in np.unique(np.r_[0,score,1]))[2]
        self.assertEqual(choose_threshold(y,score),expected)

if __name__=='__main__': unittest.main()
