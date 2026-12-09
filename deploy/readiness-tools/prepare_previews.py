"""Prepare two Preview artifacts from frozen release; no alias/protection/settings changes."""
import hashlib,json,os,re,shutil,subprocess,urllib.parse,urllib.request
from pathlib import Path
SHA='d2dcee31b1b5f0c12ab45d072059838fca44353a'
STAGE='https://idol-convicted-define-blogs.trycloudflare.com'
OFFICIAL='riskdesk-drab.vercel.app'
RELEASE=Path('release').resolve()
assert subprocess.check_output(['git','-C',str(RELEASE),'rev-parse','HEAD'],text=True).strip()==SHA
assert os.environ['VERCEL_ENV']=='preview' and os.environ['VITE_PWA_PREVIEW_API_URL']==STAGE
team=os.environ['VERCEL_ORG_ID'];project=os.environ['VERCEL_PROJECT_ID']
def get(path):
    request=urllib.request.Request('https://api.vercel.com'+path+'?'+urllib.parse.urlencode({'teamId':team}),
        headers={'Authorization':'Bearer '+os.environ['VERCEL_TOKEN']},method='GET')
    with urllib.request.urlopen(request,timeout=30) as response:return json.load(response)
project_before=get('/v9/projects/'+project)
production_id=project_before['targets']['production']['id']
with urllib.request.urlopen(STAGE+'/ready',timeout=20) as response: assert response.status==200
output=RELEASE/'.vercel/output';config=json.loads((output/'config.json').read_text())
assert any(route.get('dest','').startswith(STAGE+'/api/') for route in config['routes'])
assert all('api-52-77-1-54.sslip.io' not in route.get('dest','') for route in config['routes'])
static=output/'static';original_worker=(static/'sw.js').read_text()
assert 'riskdesk-shell-' in original_worker
for file in static.rglob('*.js'):
    assert 'https://api-52-77-1-54.sslip.io' not in file.read_text(), 'Production API must not be embedded in test artifact'
result={'release_sha':SHA,'backend':STAGE,'production_clone_exposed':False,'production_before':production_id,
    'test_alias_proposed':'riskdesk-iphone-f95bbed-pth-aimy04s-projects.vercel.app','builds':{}}
for label in ('A','B'):
    directory=Path('uat-'+label).resolve();shutil.copytree(output,directory/'.vercel/output')
    shutil.copy2(RELEASE/'.vercel/project.json',directory/'.vercel/project.json')
    (directory/'frontend').mkdir()
    target=directory/'.vercel/output/static'
    marker='iphone-'+SHA[:7]+'-'+label.lower()
    worker=re.sub(r"const CACHE = CACHE_PREFIX \+ '[^']+'", "const CACHE = CACHE_PREFIX + '"+marker+"'",original_worker)
    (target/'sw.js').write_text(worker)
    index=(target/'index.html').read_text();(target/'index.html').write_text(index+'\n<!-- Isolated iPhone UAT artifact '+label+'; application source '+SHA+' -->\n')
    (target/'_uat').mkdir();(target/'_uat/version.json').write_text(json.dumps({'release_sha':SHA,'build':label,'cache':marker}))
    args=['npx','--yes','vercel@latest','deploy','--prebuilt','--cwd',str(directory),'--token',os.environ['VERCEL_TOKEN'],
        '--meta','releaseSha='+SHA,'--meta','iphoneUat='+label,'--meta','stagingOnly=true']
    assert '--prod' not in args
    deployed=subprocess.run(args,text=True,capture_output=True)
    if deployed.returncode:
        diagnostic=deployed.stderr+'\n'+deployed.stdout
        for key in ('VERCEL_TOKEN','VERCEL_ORG_ID','VERCEL_PROJECT_ID'):
            diagnostic=diagnostic.replace(os.environ[key],'<redacted>')
        print('\n'.join(diagnostic.splitlines()[-18:]))
        raise RuntimeError('Preview deployment failed; no settings or Production deployment requested')
    urls=re.findall(r'https://[a-zA-Z0-9-]+\.vercel\.app',deployed.stdout)
    assert urls
    host=urllib.parse.urlsplit(urls[-1]).hostname;assert host!=OFFICIAL
    metadata=get('/v13/deployments/'+host)
    assert metadata['projectId']==project and metadata.get('target') in (None,'preview') and metadata['readyState']=='READY'
    result['builds'][label]={'url':'https://'+host,'deployment_id':metadata['id'],'worker_sha256':hashlib.sha256(worker.encode()).hexdigest(),'cache':marker}
assert result['builds']['A']['worker_sha256']!=result['builds']['B']['worker_sha256']
assert get('/v9/projects/'+project)['targets']['production']['id']==production_id
result['production_after']=production_id;result['aliases_or_protection_changed']=False
Path('iphone-previews.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result))
