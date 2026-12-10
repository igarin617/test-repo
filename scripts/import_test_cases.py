#!/usr/bin/env python3
"""CSV -> GitHub Issues, idempotent by a stable Test ID marker. No Projects mutations."""
import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

FIELDS = ['Test ID', 'Title', 'Team', 'Phase', 'Planned Date', 'Actual Date', 'Test Result']
RESULTS = {'未実施', 'Pass', 'Fail', 'Blocked', '未', 'OK', 'NG', '保', '外'}
ID_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$')
MARKER_PATTERN = re.compile(r'<!-- MUSK-TEST-ID: ([A-Za-z0-9_.-]+) -->')

def read_csv(path):
    with Path(path).open('r', encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != FIELDS:
            raise ValueError('CSVヘッダーは次の順番にしてください: ' + ', '.join(FIELDS))
        rows = list(reader)
    errors, seen, cleaned = [], set(), []
    for lineno, row in enumerate(rows, 2):
        if None in row:
            errors.append(f'{lineno}行目: 列数が多すぎます')
            continue
        row = {k: (v or '').strip() for k, v in row.items()}
        tid = row['Test ID']
        if not all(row[k] for k in ['Test ID', 'Title', 'Team', 'Phase', 'Planned Date']):
            errors.append(f'{lineno}行目: 必須項目が空です')
        if not ID_PATTERN.fullmatch(tid):
            errors.append(f'{lineno}行目: Test IDは英数字・ハイフン・アンダースコア・ドットのみ、100文字以内')
        if tid in seen:
            errors.append(f'{lineno}行目: Test ID重複 {tid}')
        seen.add(tid)
        for col in ['Planned Date', 'Actual Date']:
            value = row[col]
            if value:
                try:
                    if dt.date.fromisoformat(value).isoformat() != value:
                        raise ValueError()
                except ValueError:
                    errors.append(f'{lineno}行目: {col}はYYYY-MM-DD形式で入力してください')
        if row['Test Result'] not in RESULTS:
            errors.append(f'{lineno}行目: Test Result不正 {row["Test Result"]}')
        if row['Actual Date'] and row['Test Result'] in {'未実施', '未'}:
            errors.append(f'{lineno}行目: 実施日があるのに未実施です')
        if not row['Actual Date'] and row['Test Result'] in {'Pass', 'Fail', 'OK', 'NG'}:
            errors.append(f'{lineno}行目: 実施結果に対し実施日が空です')
        cleaned.append(row)
    if not rows:
        errors.append('データ行がありません')
    if errors:
        raise ValueError('\n'.join(errors))
    return cleaned

def issue_payload(row):
    tid = row['Test ID']
    # A marker allows exact-match duplicate detection independent of title edits.
    body = (f'<!-- MUSK-TEST-ID: {tid} -->\n'
            f'## テスト情報\n'
            f'- Test ID: {tid}\n'
            f'- Team: {row["Team"]}\n'
            f'- Phase: {row["Phase"]}\n'
            f'- Planned Date: {row["Planned Date"]}\n'
            f'- Actual Date: {row["Actual Date"]}\n'
            f'- Test Result: {row["Test Result"]}\n\n'
            '※初回登録情報です。実施結果はGitHub Projects側で更新してください。\n')
    return {'title': f'[{tid}] {row["Title"]}', 'body': body, 'labels': ['test']}

class GitHub:
    def __init__(self, token, repo):
        self.token, self.repo = token, repo
    def call(self, method, path, payload=None):
        url = 'https://api.github.com' + path
        data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            'Authorization': 'Bearer ' + self.token,
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28',
            'User-Agent': 'musk-csv-importer',
            'Content-Type': 'application/json'})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=30) as response:
                    return json.loads(response.read().decode('utf-8'))
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode('utf-8', errors='replace')[:350]
                if exc.code in (429, 500, 502, 503) and attempt < 2:
                    time.sleep(2 ** attempt)
                    continue
                raise RuntimeError(f'GitHub API {method} {path}: HTTP {exc.code}: {detail}') from exc
    def issues(self):
        result = []
        for page in range(1, 101):
            items = self.call('GET', f'/repos/{self.repo}/issues?state=all&per_page=100&page={page}')
            result.extend(x for x in items if 'pull_request' not in x)
            if len(items) < 100:
                return result
        raise RuntimeError('既存Issueが10000件を超えています。安全のため処理を停止します。')
    def ensure_label(self):
        try:
            self.call('GET', f'/repos/{self.repo}/labels/test')
        except RuntimeError as exc:
            if 'HTTP 404' not in str(exc):
                raise
            self.call('POST', f'/repos/{self.repo}/labels', {'name': 'test', 'color': '1D76DB', 'description': 'テスト進捗・予実管理'})
    def create_issue(self, payload):
        return self.call('POST', f'/repos/{self.repo}/issues', payload)

def main():
    p = argparse.ArgumentParser()
    p.add_argument('csv_path', type=Path)
    p.add_argument('--repo', default=os.getenv('GITHUB_REPOSITORY', ''))
    p.add_argument('--dry-run', action='store_true')
    args = p.parse_args()
    try:
        rows = read_csv(args.csv_path)  # validate entire file before any API writes
        print(f'CSV検証成功: {len(rows)}件')
        if args.dry_run:
            for row in rows:
                print('プレビュー:', issue_payload(row)['title'])
            print('DRY RUN: GitHubには登録していません')
            return 0
        token = os.getenv('GH_TOKEN') or os.getenv('GITHUB_TOKEN')
        if not args.repo or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', args.repo):
            raise ValueError('リポジトリは owner/repo 形式で指定してください')
        if not token:
            raise ValueError('GH_TOKEN / GITHUB_TOKEN が必要です')
        gh = GitHub(token, args.repo)
        existing = gh.issues()
        by_id = {}
        for item in existing:
            for tid in MARKER_PATTERN.findall(item.get('body') or ''):
                if tid in by_id:
                    raise ValueError(f'GitHubに同一Test IDが複数あります: {tid}')
                by_id[tid] = item
        # Also protect against manually created issues using the same [Test ID] title convention.
        title_ids = {}
        for item in existing:
            m = re.match(r'^\[([A-Za-z0-9_.-]+)\]', item.get('title', ''))
            if m:
                title_ids.setdefault(m.group(1), []).append(item)
        gh.ensure_label()
        created, skipped, failed = 0, 0, 0
        for row in rows:
            tid = row['Test ID']
            if tid in by_id or tid in title_ids:
                item = by_id.get(tid) or title_ids[tid][0]
                print(f'SKIP {tid}: 既存Issue #{item["number"]} (closedも対象)')
                skipped += 1
                continue
            try:
                issue = gh.create_issue(issue_payload(row))
                print(f'CREATE {tid}: {issue["html_url"]}')
                created += 1
                time.sleep(0.5)
            except Exception as exc:
                print(f'ERROR {tid}: {exc}', file=sys.stderr)
                failed += 1
        print(f'完了: 新規{created}件 / スキップ{skipped}件 / 失敗{failed}件')
        print('※Projectへの登録・フィールド更新は次の段階で実装します。')
        return 1 if failed else 0
    except (OSError, UnicodeError, csv.Error, ValueError, RuntimeError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())
