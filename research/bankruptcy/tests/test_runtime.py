import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from fastapi import HTTPException
from pydantic import ValidationError
from app.modules.bankruptcy.schemas import BankruptcyRequest
from app.modules.bankruptcy.service import load_release, predict


class RuntimeTest(unittest.TestCase):
    def test_contract_rejects_missing_extra_boolean_currency(self):
        valid=dict(features={f'X{i}':1.0 for i in range(1,19)},input_unit='dataset_native',market='US',report_year=2020)
        self.assertEqual(len(BankruptcyRequest(**valid).features),18)
        for features in [{}, {**valid['features'],'X19':2}, {**valid['features'],'X1':True}, {**valid['features'],'X1':float('inf')}, {**valid['features'],'X1':10**400}]:
            with self.assertRaises(ValidationError): BankruptcyRequest(**{**valid,'features':features})
        with self.assertRaises(ValidationError): BankruptcyRequest(**{**valid,'input_unit':'VND'})

    def test_missing_release_fails_closed(self):
        with TemporaryDirectory() as tmp:
            with self.assertRaises((ValueError,FileNotFoundError)): load_release(Path(tmp))

    def test_real_artifact_parity_and_explanation(self):
        import json
        import numpy as np
        import pandas as pd
        root=Path('/workspace/release/bankruptcy')
        if not (root/'manifest.json').exists(): self.skipTest('Train release first')
        release=load_release(root)
        sample=json.loads((root/'examples.json').read_text())[0]
        payload=BankruptcyRequest(features=sample['features'],report_year=sample['report_year'],input_unit='dataset_native',market='VN')
        result=predict(release,payload)
        expected=release.model.predict_proba(pd.DataFrame([sample['features']]))[0,1]
        self.assertAlmostEqual(result.score,float(expected),places=12)
        self.assertEqual(result.prediction,int(result.score>=result.threshold_used))
        self.assertTrue(result.scope_warning)
        self.assertEqual(result.explanation_status,'available')
        total=result.base_value+sum(v.contribution for v in result.contributions)
        actual=result.score if result.explanation_space=='probability' else np.log(result.score/(1-result.score))
        self.assertAlmostEqual(total,actual,places=5)

    def test_http_auth_validation_and_unavailable(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from app.modules.bankruptcy.router import router
        from app.api.deps import get_current_user
        from app.db.session import get_db_session
        app=FastAPI();app.include_router(router)
        app.dependency_overrides[get_db_session]=lambda: None
        with TestClient(app) as client:
            self.assertEqual(client.get('/api/v1/bankruptcy/model-info').status_code,401)
            app.dependency_overrides[get_current_user]=lambda: object()
            self.assertEqual(client.get('/api/v1/bankruptcy/model-info').status_code,503)
            self.assertEqual(client.post('/api/v1/bankruptcy/predict',json={}).status_code,422)
            root=Path('/workspace/release/bankruptcy')
            if (root/'manifest.json').exists():
                import json
                app.state.bankruptcy_model=load_release(root)
                info=client.get('/api/v1/bankruptcy/model-info')
                self.assertEqual(info.status_code,200)
                self.assertFalse(info.json()['unit_verified'])
                sample=info.json()['examples'][0]
                response=client.post('/api/v1/bankruptcy/predict',json=dict(features=sample['features'],
                     report_year=sample['report_year'],input_unit='dataset_native',market='VN'))
                self.assertEqual(response.status_code,200,response.text)
                self.assertTrue(response.json()['research_only'])

    def test_checksum_tampering(self):
        import shutil
        root=Path('/workspace/release/bankruptcy')
        if not (root/'manifest.json').exists(): self.skipTest('Train release first')
        with TemporaryDirectory() as tmp:
            for path in root.glob('*'):
                if path.is_file(): shutil.copy(path,Path(tmp)/path.name)
            (Path(tmp)/'model.joblib').write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError,'checksum'): load_release(Path(tmp))

if __name__=='__main__': unittest.main()
