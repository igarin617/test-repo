#!/usr/bin/env python3
"""Sync CSV initial values to existing GitHub Projects V2 items, never overwrite nonempty values."""
import argparse,csv,datetime,json,os,re,sys,time,urllib.request,urllib.error

COLUMNS=['Test ID','Title','Team','Phase','Planned Date','Actual Date','Test Result']
MARKER=re.compile(r'<!-- MUSK-TEST-ID: ([A-Za-z0-9_.-]+) -->')
TITLE=re.compile(r'^\[([A-Za-z0-9_.-]+)\]')
Q_PROJECT='''query($owner:String!,$number:Int!){user(login:$owner){projectV2(number:$number){id title fields(first:100){nodes{... on ProjectV2FieldCommon{id name dataType} ... on ProjectV2SingleSelectField{id name dataType options{id name}}}}}}}'''
Q_ITEMS='''query($id:ID!,$after:String){node(id:$id){... on ProjectV2{items(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{id content{... on Issue{id number repository{nameWithOwner} title body}} fieldValues(first:30){nodes{... on ProjectV2ItemFieldTextValue{field{... on ProjectV2FieldCommon{name}} text} ... on ProjectV2ItemFieldDateValue{field{... on ProjectV2FieldCommon{name}} date} ... on ProjectV2ItemFieldSingleSelectValue{field{... on ProjectV2FieldCommon{name}} name}}}}}}}}'''
Q_ISSUES='''query($owner:String!,$name:String!,$after:String){repository(owner:$owner,name:$name){issues(first:100,after:$after,states:[OPEN,CLOSED]){pageInfo{hasNextPage endCursor} nodes{id number title body}}}}'''
M_ADD='''mutation($project:ID!,$content:ID!){addProjectV2ItemById(input:{projectId:$project,contentId:$content}){item{id}}}'''
M_SET='''mutation($project:ID!,$item:ID!,$field:ID!,$value:ProjectV2FieldValue!){updateProjectV2ItemFieldValue(input:{projectId:$project,itemId:$item,fieldId:$field,value:$value}){projectV2Item{id}}}'''

class Client:
 def __init__(self,token):self.token=token
 def gql(self,query,variables):
  req=urllib.request.Request('https://api.github.com/graphql',data=json.dumps({'query':query,'variables':variables}).encode(),headers={'Authorization':'Bearer '+self.token,'Accept':'application/vnd.github+json','Content-Type':'application/json','User-Agent':'musk-project-sync'},method='POST')
  for attempt in range(3):
   try:
    with urllib.request.urlopen(req,timeout=45) as r:out=json.load(r)
    if out.get('errors'):raise RuntimeError(str(out['errors'])[:900])
    return out['data']
   except urllib.error.HTTPError as e:
    detail=e.read().decode(errors='replace')[:500]
    if e.code in (429,502,503) and attempt<2:time.sleep(2**attempt);continue
    raise RuntimeError(f'GraphQL HTTP {e.code}: {detail}') from e
 def pages(self,query,vars,path):
  after=None;nodes=[]
  for _ in range(100):
   data=self.gql(query,{**vars,'after':after});cur=data
   for key in path:cur=cur[key]
   nodes.extend(cur['nodes'])
   if not cur['pageInfo']['hasNextPage']:return nodes
   after=cur['pageInfo']['endCursor']
  raise RuntimeError('100ページ超過。処理を停止します')

def read_csv(path):
 with open(path,encoding='utf-8-sig',newline='') as f:
  r=csv.DictReader(f)
  if r.fieldnames!=COLUMNS:raise ValueError('CSV列名・順序が異なります')
  rows=list(r)
 if not rows:raise ValueError('CSVが空です')
 seen=set()
 for i,row in enumerate(rows,2):
  if None in row:raise ValueError(f'{i}行目の列数が不正')
  if any(not (row.get(k) or '').strip() for k in COLUMNS[:5]):raise ValueError(f'{i}行目に必須項目の空欄があります')
  tid=row['Test ID'].strip()
  if tid in seen:raise ValueError(f'Test ID重複: {tid}')
  seen.add(tid)
  for k in ('Planned Date','Actual Date'):
   if row[k]:
    try:
     if datetime.date.fromisoformat(row[k]).isoformat()!=row[k]:raise ValueError()
    except ValueError:raise ValueError(f'{i}行目の{k}はYYYY-MM-DD形式にしてください')
 return rows

def test_id(issue):
 if not issue:return None
 m=MARKER.search(issue.get('body') or '')
 if m:return m.group(1)
 m=TITLE.match(issue.get('title') or '')
 return m.group(1) if m else None

def field_values(item):
 vals={}
 for n in item.get('fieldValues',{}).get('nodes',[]):
  if not n or not n.get('field'):continue
  name=n['field'].get('name')
  if name:vals[name]=n.get('text') or n.get('date') or n.get('name')
 return vals

def main():
 ap=argparse.ArgumentParser()
 ap.add_argument('csv');ap.add_argument('--repo',required=True);ap.add_argument('--owner',required=True);ap.add_argument('--project-number',required=True,type=int);ap.add_argument('--apply',action='store_true')
 args=ap.parse_args()
 try:
  rows=read_csv(args.csv)
  token=os.environ.get('PROJECT_TOKEN')
  if not token:raise ValueError('PROJECT_TOKEN が未設定です（GitHub Secretsに設定）')
  if '/' not in args.repo:raise ValueError('repoはowner/repo形式')
  client=Client(token)
  data=client.gql(Q_PROJECT,{'owner':args.owner,'number':args.project_number})
  project=(data.get('user') or {}).get('projectV2')
  if not project:raise ValueError('個人Projectが見つかりません。owner、number、トークン権限を確認')
  pid=project['id'];fields={x['name']:x for x in project['fields']['nodes'] if x and x.get('name')}
  required=['Test ID','Team','Phase','Planned Date','Actual Date','Test Result','Status']
  missing=[f for f in required if f not in fields]
  if missing:raise ValueError('Projectにフィールドがありません: '+', '.join(missing))
  # Avoid a silent misconfiguration for any custom field.
  for name in ('Test ID','Team','Phase','Planned Date','Actual Date','Test Result'):
   typ=fields[name].get('dataType')
   expected='DATE' if 'Date' in name else 'TEXT' if name in ('Test ID','Team') else 'SINGLE_SELECT'
   if typ!=expected:raise ValueError(f'{name} の型が想定外: {typ} (期待 {expected})')
  items=client.pages(Q_ITEMS,{'id':pid},['node','items'])
  project_by_issue={n['content']['id']:n for n in items if n and n.get('content') and n['content'].get('id')}
  repo_owner,repo_name=args.repo.split('/',1)
  issues=client.pages(Q_ISSUES,{'owner':repo_owner,'name':repo_name},['repository','issues'])
  issue_by_id={}
  for issue in issues:
   tid=test_id(issue)
   if tid:
    if tid in issue_by_id:raise ValueError('Issue側のTest IDが重複: '+tid)
    issue_by_id[tid]=issue
  errors=[];operations=[]
  for row in rows:
   tid=row['Test ID'];issue=issue_by_id.get(tid)
   if not issue:errors.append('Issue未作成: '+tid);continue
   item=project_by_issue.get(issue['id']);existing=field_values(item) if item else {}
   changes=[]
   for name in ('Test ID','Team','Phase','Planned Date','Actual Date','Test Result'):
    val=(row[name] or '').strip()
    if not val:continue
    # Planned Date is CSV-owned: update only when the date actually differs.
    # Other existing fields (including execution results and Status) remain protected.
    if name == 'Planned Date':
     if existing.get(name) == val:continue
    elif existing.get(name):continue
    field=fields[name]
    if field.get('dataType')=='SINGLE_SELECT':
     opt=next((x for x in field.get('options',[]) if x['name']==val),None)
     if not opt:errors.append(f'{tid}: {name} の選択肢「{val}」がありません');continue
     value={'singleSelectOptionId':opt['id']}
    elif field.get('dataType')=='DATE':value={'date':val}
    else:value={'text':val}
    changes.append((name,field['id'],value))
   # Set Todo only on newly added items; do not reset existing statuses.
   if not item:
    status=fields['Status'];option=next((x for x in status.get('options',[]) if x['name'].lower() in ('todo','to do','未着手','未実施')),None)
    if option:changes.append(('Status',status['id'],{'singleSelectOptionId':option['id']}))
   operations.append((tid,issue,item,changes))
  if errors:raise ValueError('事前検証で停止:\n'+'\n'.join(errors))
  print(f'Project: {project["title"]} / CSV: {len(rows)}件 / 一致Issue: {len(operations)}件 / MODE: {"APPLY" if args.apply else "PREVIEW"}')
  for tid,issue,item,changes in operations:
   print(f'{tid}: {"既存Project項目" if item else "Projectに追加"} / 設定候補: {[x[0] for x in changes]}')
   if not args.apply:continue
   if not item:
    data=client.gql(M_ADD,{'project':pid,'content':issue['id']});item={'id':data['addProjectV2ItemById']['item']['id']}
   for name,fid,value in changes:
    client.gql(M_SET,{'project':pid,'item':item['id'],'field':fid,'value':value})
    time.sleep(.2)
  print('完了。Planned DateはCSVに同期し、その他の既存値は保護しました。' if args.apply else 'プレビュー完了。変更は行っていません。')
  return 0
 except (ValueError,RuntimeError,KeyError,urllib.error.URLError) as e:
  print('ERROR:',e,file=sys.stderr);return 1
if __name__=='__main__':sys.exit(main())
