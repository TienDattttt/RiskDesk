"""Read selected Vercel control metadata. No secrets or settings are exported/mutated."""
import json,os,urllib.request,urllib.parse
from pathlib import Path
team=os.environ['VERCEL_ORG_ID'];project=os.environ['VERCEL_PROJECT_ID']
def get(path,**parameters):
    query=urllib.parse.urlencode({'teamId':team,**parameters})
    req=urllib.request.Request('https://api.vercel.com'+path+'?'+query,method='GET',
        headers={'Authorization':'Bearer '+os.environ['VERCEL_TOKEN']})
    with urllib.request.urlopen(req,timeout=30) as response:return json.load(response)
def deployment(value):
    return {key:value.get(key) for key in ('id','uid','url','target','readyState','state','createdAt')}
p=get('/v9/projects/'+project)
assert p['id']==project
link=p.get('link') or {}
result={'project':{key:p.get(key) for key in ('id','accountId','name','framework','rootDirectory','nodeVersion','gitForkProtection','gitDeploymentEnabled','gitProviderOptions')},
    'git_link':{key:link.get(key) for key in ('type','repo','org','productionBranch','deployHooks') if key!='deployHooks'},
    'protection':{'ssoProtection':p.get('ssoProtection'),'passwordProtectionConfigured':bool(p.get('passwordProtection')),'trustedIpsConfigured':bool(p.get('trustedIps'))},
    'ignore_build_command_configured':bool(p.get('commandForIgnoringBuildStep')),
    'production_target':deployment((p.get('targets') or {}).get('production') or {}),
    'available_property_names':sorted(p.keys())}
result['domains']=[{key:item.get(key) for key in ('name','gitBranch','redirect','verified')} for item in get('/v9/projects/'+project+'/domains').get('domains',[])]
result['environment_names']=[{key:item.get(key) for key in ('key','target','type','gitBranch')} for item in get('/v10/projects/'+project+'/env').get('envs',[])]
result['recent_deployments']=[deployment(item) for item in get('/v6/deployments',projectId=project,limit=12).get('deployments',[])]
Path('vercel-controls.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps({'project':p['name'],'metadata_written':True,'secret_values_exported':False,'settings_changed':False}))
