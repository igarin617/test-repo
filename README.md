# MUSK テスト運用 GitHub Projects 版（プロトタイプ）

## 変更点

旧版の `index.html` / `app.js` / `data/demo.json` / `.github/workflows/pages.yml` は不要です。**GitHub Pagesを使いません。** GitHub IssuesとProjectsを管理画面・共有データの原本にします。

過去案件のExcel（結合テスト進捗管理（日次）、故障一覧、品質評価、スケジュール）を機能の参考とし、デモには架空のデータだけを使用しています。

## まず手動で作る（CLI不要）

1. GitHubで `test-repo` を開く。`Issues` が有効か確認。
2. プロフィール（または組織）の `Projects` → `New project` → `Table` → タイトルを `MUSK 結合テスト管理` にする。
3. `+ Add item` → `Add item from repository` で `test-repo` を選択。先に作ったIssueを追加する。DraftではなくIssueとして作る。
4. `+`（フィールド追加）から以下のフィールドを設定する。
5. Viewを追加し `Table`（全件一覧）、`Board`（Status別）、`Roadmap`（予定日）を作成する。
6. `Insights` でStatus別の件数を確認する。

### フィールド一覧

| フィールド | 型 | 用途 |
|---|---|---|
| Status | Single select（既定） | 未着手 / 実施中 / 完了（またはTodo/In progress/Done） |
| Team | Text | チーム |
| Phase | Single select | ITB / ST / ST-03 |
| Test ID | Text | テストID |
| Planned Date | Date | 実施予定日 |
| Actual Date | Date | 実施日 |
| Test Result | Single select | 未実施 / Pass / Fail / Blocked |
| Severity | Single select | 低 / 中 / 高 / 重大 |
| Cause Phase | Single select | 作り込み工程 |
| Due Date | Date | 障害対応期限 |
| Approval | Single select | 申請中 / 承認 / 却下 / 完了 |

`Status=完了` と `Test Result=Fail` は両立します。実施完了と合格を混同しないでください。

### Issueテンプレート

`.github/ISSUE_TEMPLATE/` にテスト・障害・変更の3種類を用意。リポジトリの `Issues` → `New issue` から選べます。作成したIssueをProjectに追加します。

### デモIssue

`sample/demo-issues.csv` に4件の架空サンプルがあります。最初は手動でIssueを登録するか、下記スクリプトで作成してください。

## 自動セットアップ（Windows PowerShell + GitHub CLI）

GitHub CLI `gh` が使える場合は、リポジトリのルートで以下を実行します。

```powershell
gh auth login
gh auth refresh -s project
./scripts/setup-project.ps1 -Repo "ユーザー名/test-repo" -SeedDemo
```

- 新しいProjectを1つ作り、カスタムフィールドを追加し、架空Issue4件を作成してProjectに追加します。
- 既存Projectへの再実行は想定していません。**再実行すると別のProjectと重複Issueが作成されます。**
- GitHub CLIが未導入、組織ポリシーによりCLIが禁止、Projects権限がない場合は手動手順を使用してください。
- `gh auth refresh -s project` で追加権限が必要です。組織のセキュリティポリシーに従ってください。
- フィールドの値（各Issueのチームや日付等）はProjectのTableから入力してください。スクリプトはフィールド作成までです。

## Excel運用との対応

| 旧Excel | GitHub |
|---|---|
| 日次進捗管理 | Test Issue + Projects Table |
| テストスケジュール | Planned Date + Roadmap |
| 故障一覧 | Bug Issue + Severity / Cause Phase |
| 変更管理 | Change Issue + Approval |
| 品質評価 | Projects Insights（基本件数） + 別途集計 |

**制限：** Projects標準のInsightsだけでは、基準日時点の計画消化件数・実績消化件数・故障密度・過去時点の予実再現を完全には実現できません。実運用時は、定期スナップショットとGitHub APIによる集計を追加してください。今回はGitHub標準画面で共同管理することを優先しています。

## 既存のtest-repoを修正する

1. 旧版の `index.html`, `app.js`, `data/demo.json`, `.github/workflows/pages.yml` を削除する（Pagesが不要なため）。
2. このZIPの `.github/ISSUE_TEMPLATE/` を上書き・追加する。既存の `bug_report.yml` と `change_request.yml` は削除または新テンプレートに統一する。
3. `README.md`, `scripts/`, `sample/` をアップロードする。
4. GitHub上でProjectを新規作成する（**ファイルのアップロードだけではProjectは作成されません**）。

**重要：** 実際の案件データをPublicリポジトリに登録しないでください。PrivateのままProjectsを利用する構成です。
