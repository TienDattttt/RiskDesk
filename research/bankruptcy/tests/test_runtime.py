import unittest
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4
from pydantic import ValidationError
from app.modules.bankruptcy.schemas import BankruptcyRequest
from app.modules.bankruptcy.service import load_release, predict

REPO_ROOT = Path(__file__).resolve().parents[3]
RELEASE_ROOT = REPO_ROOT / 'release' / 'bankruptcy'


class RuntimeTest(unittest.TestCase):
    def test_contract_rejects_missing_extra_boolean_currency(self):
        valid=dict(features={f'X{i}':1.0 for i in range(1,19)},input_unit='dataset_native',market='US',report_year=2020)
        self.assertEqual(len(BankruptcyRequest(**valid).features),18)
        for features in [{}, {**valid['features'],'X19':2}, {**valid['features'],'X1':True}, {**valid['features'],'X1':float('inf')}, {**valid['features'],'X1':10**400}, {**valid['features'],'X10':-500.0}, {**valid['features'],'X8':-1000.0}, {**valid['features'],'X1':2.0,'X10':1.0}, {**valid['features'],'X14':2.0,'X17':1.0}, {**valid['features'],'X5':2.0,'X1':1.0}]:
            with self.assertRaises(ValidationError): BankruptcyRequest(**{**valid,'features':features})
        with self.assertRaises(ValidationError): BankruptcyRequest(**{**valid,'input_unit':'VND'})
        with self.assertRaises(ValidationError): BankruptcyRequest(**{**valid,'market':'VN'})

    def test_missing_release_fails_closed(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises((ValueError,FileNotFoundError)): load_release(Path(tmp))

    def test_real_artifact_parity_and_explanation(self):
        import numpy as np
        import pandas as pd
        root=RELEASE_ROOT
        self.assertTrue((RELEASE_ROOT / 'manifest.json').is_file(), 'Bankruptcy release manifest is required')
        release=load_release(root)
        sample=json.loads((root/'examples.json').read_text(encoding='utf8'))[0]
        payload=BankruptcyRequest(features=sample['features'],report_year=sample['report_year'],input_unit='dataset_native',market='US')
        result=predict(release,payload)
        expected=release.model.predict_proba(pd.DataFrame([sample['features']]))[0,1]
        self.assertAlmostEqual(result.score,float(expected),places=12)
        self.assertEqual(result.prediction,int(result.score>=result.threshold_used))
        self.assertTrue(result.scope_warning)
        self.assertEqual(result.explanation_status,'available')
        total=result.base_value+sum(v.contribution for v in result.contributions)
        actual=result.score if result.explanation_space=='probability' else np.log(result.score/(1-result.score))
        self.assertAlmostEqual(total,actual,places=5)

    def test_http_auth_validation_prediction_and_audit(self):
        import httpx

        required = ('BANKRUPTCY_TEST_BASE_URL', 'BANKRUPTCY_TEST_EMAIL',
                    'BANKRUPTCY_TEST_PASSWORD')
        for name in required:
            self.assertTrue(os.environ.get(name), f'{name} is required; run backend/tests/run-real-data-e2e.ps1')
        self.assertTrue((RELEASE_ROOT / 'manifest.json').is_file())
        release = load_release(RELEASE_ROOT)
        with httpx.Client(base_url=os.environ['BANKRUPTCY_TEST_BASE_URL'], timeout=30) as client:
            self.assertEqual(client.get('/api/v1/bankruptcy/model-info').status_code, 401)
            login = client.post('/api/v1/auth/login', json={
                'email': os.environ['BANKRUPTCY_TEST_EMAIL'],
                'password': os.environ['BANKRUPTCY_TEST_PASSWORD'],
            })
            self.assertEqual(login.status_code, 200, 'Disposable-stack login failed')
            user_id = login.json()['user_info']['id']
            client.headers['Authorization'] = 'Bearer ' + login.json()['access_token']
            self.assertEqual(client.post('/api/v1/bankruptcy/predict', json={}).status_code, 422)
            info = client.get('/api/v1/bankruptcy/model-info')
            self.assertEqual(info.status_code, 200, info.text)
            self.assertFalse(info.json()['unit_verified'])
            self.assertEqual(info.json()['model_version'], release.metadata['model_version'])
            sample = release.examples[0]
            payload = dict(features=sample['features'], report_year=sample['report_year'],
                           input_unit='dataset_native', market='US')
            request_id = uuid4().hex
            response = client.post('/api/v1/bankruptcy/predict', json=payload,
                                   headers={'X-Request-ID': request_id})
            self.assertEqual(response.status_code, 200, response.text)
            result = response.json()
            self.assertAlmostEqual(result['score'], predict(release, BankruptcyRequest(**payload)).score, places=12)
            self.assertEqual(result['artifact_sha256'], release.digest)
            self.assertTrue(result['research_only'])
            self.assertEqual(result['target_year'], sample['report_year'] + 1)
            self.assertEqual(result['explanation_status'], 'available')
            # The admin endpoint reads persisted SQL Server AuditLog rows. This
            # verifies persistence over real HTTP without a host ODBC driver.
            audit = client.get('/api/v1/admin/audit-logs', params={
                'user_id': user_id, 'action': 'bankruptcy.predict', 'page_size': 100,
            })
            self.assertEqual(audit.status_code, 200, audit.text)
            matching = [row for row in audit.json()['items'] if row['request_id'] == request_id]
            self.assertEqual(len(matching), 1, 'Prediction must persist exactly one correlated audit record')
            event = matching[0]
            self.assertGreater(event['id'], 0)
            self.assertEqual(event['request_id'], request_id)
            self.assertEqual(event['user_id'], user_id)
            self.assertEqual(event['action'], 'bankruptcy.predict')
            self.assertEqual(event['payload']['status_code'], 200)
            self.assertEqual(event['payload']['endpoint'], '/api/v1/bankruptcy/predict')

    def test_checksum_tampering(self):
        import shutil
        root=RELEASE_ROOT
        self.assertTrue((RELEASE_ROOT / 'manifest.json').is_file(), 'Bankruptcy release manifest is required')
        with TemporaryDirectory() as tmp:
            for path in root.glob('*'):
                if path.is_file(): shutil.copy(path,Path(tmp)/path.name)
            (Path(tmp)/'model.joblib').write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'checksum'): load_release(Path(tmp))

if __name__=='__main__': unittest.main()
