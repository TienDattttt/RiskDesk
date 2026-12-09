"""Only the explicitly approved iPhone UAT alias may be assigned or unprotected."""
import hashlib,json,os,time,urllib.request,urllib.parse,urllib.error
from pathlib import Path
HOST='riskdesk-iphone-f95bbed-pth-aimy04s-projects.vercel.app'
SHA='83efe9b606dca8e8f9cc14cc806b8ffca36ff4ca'
assert os.environ.get('APPROVED_UAT_ALIAS')==HOST
phase=json.loads(Path('deploy/readiness-tools/iphone-phase.json').read_text())['phase']
assert phase in ('A','B')
builds=json.loads(Path('deploy/readiness-tools/iphone-builds.json').read_text())
assert builds['release_sha']==SHA and builds['production_clone_exposed'] is False
project=os.environ['VERCEL_PROJECT_ID'];team=os.environ['VERCEL_ORG_ID']
def api(method,path,body=None):
    query=urllib.parse.urlencode({'teamId':team})
    req=urllib.request.Request('https://api.vercel.com'+path+'?'+query,method=method,
        headers={'Authorization':'Bearer '+os.environ['VERCEL_TOKEN'],'Content-Type':'application/json'},
        data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(req,timeout=30) as response:return json.load(response)
def public(path):
    with urllib.request.urlopen('https://'+HOST+path,timeout=30) as response:
        assert urllib.parse.urlsplit(response.url).hostname==HOST,'SSO exception not yet public'
        return response.status,dict(response.headers),response.read()
production=api('GET','/v9/projects/'+project)['targets']['production']['id']
target=builds['builds'][phase]
metadata=api('GET','/v13/deployments/'+target['deployment_id'])
assert metadata['projectId']==project and metadata.get('target') in (None,'preview') and metadata['readyState']=='READY'
assert metadata.get('meta',{}).get('releaseSha')==SHA and metadata.get('meta',{}).get('iphoneUat')==phase
previous_id=None
try:
    previous=api('GET','/v13/deployments/'+HOST)
    previous_id=previous['id']
    # Only the old approved pair and the fixed pair may own this UAT origin.
    allowed_previous={v['deployment_id'] for v in builds['builds'].values()} | {
        'dpl_AVbxeY5jBoQ9LFAfHXJ9eH5MrLBF','dpl_8J2CsNhm9sUPetU1mhQDuxEVe6zK',
        'dpl_Db3h2E1rVbpfcTjZqQvtD8HxRkGw','dpl_DfUxcKVJjGXZikvEnh3WoSrvVMsX'}
    assert previous['projectId']==project and previous['id'] in allowed_previous
except urllib.error.HTTPError as error:
    if error.code!=404:raise
if previous_id!=target['deployment_id']:
    api('POST','/v2/deployments/'+target['deployment_id']+'/aliases',{'alias':HOST})
try: public('/')
except Exception:
    api('PATCH','/aliases/'+HOST+'/protection-bypass',{'override':{'scope':'alias-protection-override','action':'create'}})
for attempt in range(20):
    try:
        status,headers,body=public('/_uat/version.json');value=json.loads(body)
        assert status==200 and value['build']==phase and value['release_sha']==SHA
        break
    except Exception:
        if attempt==19:raise
        time.sleep(2)
for attempt in range(20):
    status,headers,body=public('/sw.js')
    if status==200 and hashlib.sha256(body).hexdigest()==target['worker_sha256']:
        break
    if attempt==19:raise AssertionError('Worker did not converge to the exact approved hash')
    time.sleep(2)
assert 'no-store' in next(v for k,v in headers.items() if k.lower()=='cache-control')
# Require a coherent version/worker pair after alias propagation, never waive hashes.
status,headers,body=public('/_uat/version.json');value=json.loads(body)
assert status==200 and value['build']==phase and value['release_sha']==SHA
status,headers,body=public('/manifest.webmanifest');manifest=json.loads(body)
assert manifest['display']=='standalone' and manifest['start_url']=='/' and manifest['scope']=='/'
status,headers,body=public('/api/v1/public/overview');assert status==200
try:public('/api/v1/watchlists');raise AssertionError('Private API must require authentication')
except urllib.error.HTTPError as error:assert error.code==401
assert api('GET','/v9/projects/'+project)['targets']['production']['id']==production
result={'origin':'https://'+HOST,'phase':phase,'release_sha':SHA,'deployment_id':target['deployment_id'],
    'worker_sha256':target['worker_sha256'],'public_https':True,'manifest':True,'private_api_unauthorized':401,
    'production_deployment_unchanged':production,'project_wide_protection_changed':False,'physical_iphone_acceptance':'pending'}
Path('iphone-active.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result))
