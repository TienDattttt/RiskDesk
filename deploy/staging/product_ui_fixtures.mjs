// Deterministic UI-only fixtures derived from the existing typed contract. Never sent to the backend.
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
const require=createRequire(new URL('../../frontend/package.json',import.meta.url))
const ts=require('typescript')
const file=fileURLToPath(new URL('../../frontend/src/lib/generated-api.ts',import.meta.url))
const program=ts.createProgram([file],{strict:true,target:ts.ScriptTarget.ES2022}),checker=program.getTypeChecker(),source=program.getSourceFile(file)
const declarations=source.statements.filter(ts.isInterfaceDeclaration)
const schemaNode=declarations.find(n=>n.name.text==='components').members.find(n=>n.name.getText(source)==='schemas')
const schemaType=checker.getTypeAtLocation(schemaNode)
const pathNode=declarations.find(n=>n.name.text==='paths'),pathType=checker.getTypeAtLocation(pathNode)
function concrete(type){return type?.isUnion()?type.types.find(t=>!(t.flags&(ts.TypeFlags.Undefined|ts.TypeFlags.Null|ts.TypeFlags.Never)))??type:type}
function property(type,key){type=concrete(type);const symbol=type&&checker.getPropertyOfType(type,key);return symbol&&concrete(checker.getTypeOfSymbolAtLocation(symbol,symbol.valueDeclaration??source))}
function make(type,key='',filled=false,index=0,depth=0){
  type=concrete(type)
  if(!type||depth>11)return null
  if(type.flags&ts.TypeFlags.StringLiteral)return type.value
  if(type.flags&ts.TypeFlags.NumberLiteral)return type.value
  if(type.flags&ts.TypeFlags.BooleanLiteral)return type.intrinsicName==='true'
  if(type.flags&ts.TypeFlags.Boolean)return true
  if(type.flags&ts.TypeFlags.String){
    if(/ticker/.test(key))return ['AAA','AAM','AAT'][index%3]
    if(/feature$|metric$/.test(key))return ['debt_to_assets','roa'][index%2]
    if(/email/.test(key))return 'ui-only@example.test'
    if(/_at$|date/.test(key))return '2026-01-01T00:00:00Z'
    if(/version/.test(key))return 'model-1'
    if(key==='model_family')return 'vn_distress'
    if(key==='stage')return 'production'
    return 'Nội dung minh họa '+(index+1)
  }
  if(type.flags&ts.TypeFlags.Number){
    if(/year/.test(key))return 2025-index
    if(/score|threshold|contribution|value|auc|precision|recall|accuracy|f1|probability/.test(key))return 0.4+index*0.1
    if(/page_size/.test(key))return 20
    if(key==='page')return 1
    return index+1
  }
  if(checker.isArrayType(type)||checker.isTupleType(type)){
    if(!filled)return []
    const item=checker.getTypeArguments(type)[0]
    return [0,1].map(i=>make(item,key,filled,i,depth+1))
  }
  const props=checker.getPropertiesOfType(type)
  if(!props.length)return {}
  return Object.fromEntries(props.map(prop=>[prop.name,make(checker.getTypeOfSymbolAtLocation(prop,prop.valueDeclaration??source),prop.name,filled,index,depth+1)]))
}
export function schemaSample(name,filled=false){return make(property(schemaType,name),name,filled)}
export function responseSample(path,filled=false,method='get'){
  const route=checker.getPropertiesOfType(pathType).find(prop=>new RegExp('^'+prop.name.replace(/\{[^}]+\}/g,'[^/]+')+'$').test(path))
  if(!route)return null
  const operation=property(property(pathType,route.name),method)
  const responses=property(operation,'responses')
  const success=property(responses,'200')??property(responses,'201')
  return make(property(property(success,'content'),'application/json'),'response',filled)
}
