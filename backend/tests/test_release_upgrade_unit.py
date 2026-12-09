"""Exercise real release shell orchestration against recording commands; no deploy."""
import json,os,subprocess,tempfile,unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
class ReleaseUpgradeTests(unittest.TestCase):
    def test_fail_closed_and_never_initialize_or_import(self):
        with tempfile.TemporaryDirectory() as temporary:
            d=Path(temporary);log=d/'commands'
            docker=d/'docker'
            docker.write_text('''#!/bin/sh
printf '%s\\n' "$*" >> "$COMMAND_LOG"
case "$*" in
  'exec riskdesk-prod-api-1 python -c'*) echo 0009;;
esac
exit 0
''');docker.chmod(0o755)
            curl=d/'curl';curl.write_text('#!/bin/sh\nexit "${CURL_FAIL:-0}"\n');curl.chmod(0o755)
            env=os.environ.copy();env.update(PATH=str(d)+':'+env['PATH'],COMMAND_LOG=str(log),
                RELEASE_SHA='a'*40,RELEASE_BACKEND_IMAGE='riskdesk-backend:'+'a'*40,
                RELEASE_ENV_FILE=str(d/'prod.env'),RELEASE_COMPOSE_ENV_FILE=str(d/'release.env'),
                RELEASE_API_READY_URL='https://api-52-77-1-54.sslip.io/ready')
            (d/'prod.env').touch();(d/'release.env').touch()
            script=str(ROOT/'deploy/release/upgrade.sh')
            result=subprocess.run(['bash',script,'--apply'],env=env,capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn('stop beat',log.read_text())
            env.update(APPROVED_RELEASE_SHA='a'*40,BACKUP_RESTORE_VERIFIED='true',WRITES_FROZEN_AND_QUEUE_DRAINED='true')
            result=subprocess.run(['bash',script,'--apply'],env=env,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr.decode())
            commands=log.read_text()
            self.assertIn('--no-deps --no-build --pull never',commands)
            self.assertNotIn('db-init',commands);self.assertNotIn('release-init',commands)
            self.assertNotIn('alembic upgrade',commands);self.assertNotIn('install_release',commands)
            env['CURL_FAIL']='22'
            result=subprocess.run(['bash',script,'--apply'],env=env,capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertNotIn('Backend ready',result.stdout.decode())

if __name__=='__main__': unittest.main()
