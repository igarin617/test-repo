#!/usr/bin/env python3
"""Stage 1: Validate a CSV and preview Issue payloads. No GitHub mutation."""
import argparse
import csv
import datetime as dt
import json
import sys
from pathlib import Path

FIELDS = ['Test ID', 'Title', 'Team', 'Phase', 'Planned Date', 'Actual Date', 'Test Result']
RESULTS = {'未実施', 'Pass', 'Fail', 'Blocked', '未', 'OK', 'NG', '保', '外'}

def valid_date(value):
    try:
        return dt.date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False

def main():
    p = argparse.ArgumentParser(description='Validate test-case CSV without creating GitHub issues')
    p.add_argument('csv_path', type=Path)
    p.add_argument('--output', type=Path, default=Path('issue-preview.json'))
    args = p.parse_args()
    try:
        with args.csv_path.open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            if reader.fieldnames is None or reader.fieldnames != FIELDS:
                raise ValueError('CSVヘッダーが指定形式と異なります: ' + ', '.join(FIELDS))
            rows = list(reader)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        print('ERROR:', exc, file=sys.stderr)
        return 1
    errors = []
    seen = set()
    previews = []
    for n, r in enumerate(rows, 2):
        if None in r:
            errors.append(f'{n}行目: 列数が多すぎます')
            continue
        r = {k: (v or '').strip() for k, v in r.items()}
        if any(not r[k] for k in ['Test ID', 'Title', 'Team', 'Phase', 'Planned Date']):
            errors.append(f'{n}行目: 必須項目が空です')
        if r['Test ID'] in seen:
            errors.append(f'{n}行目: Test IDが重複しています: {r["Test ID"]}')
        seen.add(r['Test ID'])
        for field in ['Planned Date', 'Actual Date']:
            if r[field] and not valid_date(r[field]):
                errors.append(f'{n}行目: {field} はYYYY-MM-DD形式にしてください')
        if r['Test Result'] not in RESULTS:
            errors.append(f'{n}行目: Test Resultが未定義です: {r["Test Result"]}')
        if r['Actual Date'] and r['Test Result'] in {'未実施', '未'}:
            errors.append(f'{n}行目: 実施日があるのに未実施です')
        if not r['Actual Date'] and r['Test Result'] in {'Pass', 'Fail', 'OK', 'NG'}:
            errors.append(f'{n}行目: 実施結果があるのに実施日が空です')
        previews.append({
            'title': f'[{r["Test ID"]}] {r["Title"]}',
            'labels': ['test'],
            'body': f'## テスト情報\n- Test ID: {r["Test ID"]}\n- Team: {r["Team"]}\n- Phase: {r["Phase"]}\n- Planned Date: {r["Planned Date"]}\n- Actual Date: {r["Actual Date"]}\n- Test Result: {r["Test Result"]}',
            'project_fields': r,
        })
    if not rows:
        errors.append('CSVにデータ行がありません')
    if errors:
        for e in errors:
            print('ERROR:', e, file=sys.stderr)
        print(f'検証失敗: {len(errors)}件のエラー', file=sys.stderr)
        return 1
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(previews, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'検証成功: {len(previews)}件。Issue作成プレビュー: {args.output}')
    print('GitHubへの登録は実行していません。')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
