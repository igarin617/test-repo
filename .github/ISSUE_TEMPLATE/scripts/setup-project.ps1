param([Parameter(Mandatory=$true)][string]$Repo,[string]$ProjectTitle='MUSK 結合テスト管理',[switch]$SeedDemo)
$ErrorActionPreference='Stop'
function RunGh([string[]]$Arguments){
  $output = & gh @Arguments 2>&1
  if ($LASTEXITCODE -ne 0) { throw "gh $($Arguments -join ' ') failed: $output" }
  return ($output | Out-String).Trim()
}
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {throw 'GitHub CLI (gh) をインストールしてください。'}
$repoJson=RunGh @('repo','view',$Repo,'--json','owner,name,viewerPermission') | ConvertFrom-Json
$owner=$repoJson.owner.login
Write-Host "Repository: $Repo / owner: $owner"
foreach($l in @('test','bug','change')){
  $existing=RunGh @('label','list','--repo',$Repo,'--limit','100','--json','name') | ConvertFrom-Json
  if($l -notin @($existing | ForEach-Object {$_.name})) {RunGh @('label','create',$l,'--repo',$Repo,'--color','1D76DB') | Out-Null}
}
# gh project create works with a user or organization owner. Requires project scope.
$pj=RunGh @('project','create','--owner',$owner,'--title',$ProjectTitle,'--format','json') | ConvertFrom-Json
$number=[string]$pj.number
Write-Host "Created project #$number"
$fields=@(
 @('Team','text'),@('Phase','single_select'),@('Test ID','text'),@('Planned Date','date'),@('Actual Date','date'),
 @('Test Result','single_select'),@('Severity','single_select'),@('Cause Phase','single_select'),@('Due Date','date'),@('Approval','single_select')
)
$options=@{'Phase'='ITB,ST,ST-03';'Test Result'='未実施,Pass,Fail,Blocked';'Severity'='低,中,高,重大';'Cause Phase'='要件定義,基本設計,詳細設計,製造,結合テスト,調査中';'Approval'='申請中,承認,却下,完了'}
foreach($f in $fields){
  $args=@('project','field-create',$number,'--owner',$owner,'--name',$f[0],'--data-type',$f[1])
  if($options.ContainsKey($f[0])){$args+=@('--single-select-options',$options[$f[0]])}
  RunGh $args | Out-Null
  Write-Host "Field: $($f[0])"
}
if($SeedDemo){
  $samples=@(
    @{label='test';title='[DEMO][ITB-001] API正常系確認';body='テストID: ITB-001`nチーム: AI基盤`n予定日: 2026-12-10`n結果: 未実施'},
    @{label='test';title='[DEMO][ITB-002] 異常系確認';body='テストID: ITB-002`nチーム: 機能開発`n予定日: 2026-12-11`n結果: 未実施'},
    @{label='bug';title='[DEMO][BUG-001] エラー表示不一致';body='関連テスト: ITB-002`n重大度: 中`n作り込み工程: 詳細設計'},
    @{label='change';title='[DEMO][CHG-001] 応答仕様変更';body='対象: ITB-002`n承認: 申請中'}
  )
  foreach($x in $samples){
    $url=RunGh @('issue','create','--repo',$Repo,'--title',$x.title,'--body',($x.body -replace '`n',"`n"),'--label',$x.label)
    RunGh @('project','item-add',$number,'--owner',$owner,'--url',$url) | Out-Null
    Write-Host "Added: $url"
  }
}
Write-Host "Project created. Open it from the owner's Projects tab. Configure Table/Board/Roadmap and Status manually as described in README."
