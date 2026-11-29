"""Package validated GD5 outputs; publish large artifacts as a GitHub release.

GitHub authentication is read from the existing Git credential helper into memory.
No tokens, passwords or credential responses are printed or written to disk.
"""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT / 'Testbed_Online_Boutique'
PREP = LAB / 'data-prep'
DELIVERY = PREP / '_delivery'
TAG = 'gd5-data-v1-20261130'
NAME = 'gd5-data-20261130-v1.tar.gz'
REPOSITORY = 'SonProCode/kernel-notes'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')


def verify_checksums(folder):
    for line in (folder / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest, name = line.split('  ', 1)
        if sha(folder / name) != digest:
            raise ValueError('Dataset checksum differs: ' + name)


def package():
    main = LAB / 'derived/gd5-prep-v1'
    auxiliary = LAB / 'derived/gd5-admin-known-20261130'
    report = read(main / 'reports/quality-report.json')
    manifest = read(main / 'dataset-manifest.json')
    if not report['passed'] or not report['full_cohort'] or manifest['status'] != 'prepared' or manifest['run_count'] != 24:
        raise ValueError('Main dataset is not validated')
    if read(auxiliary / 'dataset-manifest.json')['status'] != 'prepared_auxiliary_only':
        raise ValueError('Auxiliary data is not ready')
    for folder in (main, auxiliary):
        verify_checksums(folder)
    DELIVERY.mkdir(exist_ok=True)
    archive = DELIVERY / NAME
    if archive.exists():
        raise FileExistsError('Package exists: use the publish command to resume without rebuilding it')
    with archive.open('wb') as f, gzip.GzipFile(fileobj=f, mode='wb', filename='', mtime=0, compresslevel=1) as gz:
        with tarfile.open(fileobj=gz, mode='w|', format=tarfile.PAX_FORMAT) as tar:
            for folder in (main, auxiliary):
                for path in sorted(folder.rglob('*')):
                    if not path.is_file() or '_work' in path.parts:
                        continue
                    info = tar.gettarinfo(str(path), arcname=folder.name + '/' + path.relative_to(folder).as_posix())
                    info.mtime, info.uid, info.gid, info.uname, info.gname, info.mode = 0, 0, 0, '', '', 0o644
                    with path.open('rb') as data:
                        tar.addfile(info, data)
    digest = sha(archive)
    checksum = DELIVERY / (NAME + '.sha256')
    checksum.write_text(f'{digest}  {NAME}\n', encoding='utf-8')
    published = PREP / 'published'
    for folder in (main, auxiliary):
        dest = published / folder.name
        dest.mkdir(parents=True, exist_ok=False)
        for path in folder.iterdir():
            if path.is_file():
                shutil.copyfile(path, dest / path.name)
        for name in ('reports', 'previews', 'baseline'):
            if (folder / name).exists():
                shutil.copytree(folder / name, dest / name)
        # Canonical, event labels and Parquet remain in the release, not the Pages tree.
        (dest / 'ARTIFACT-NOTE.md').write_text('''# Bản báo cáo nhẹ trong repository

Thư mục này là báo cáo, preview và metadata của bộ đầy đủ; không chứa canonical hay Parquet. SHA256SUMS ở đây mô tả bộ đầy đủ trong release, nên chỉ chạy kiểm toàn bộ checksum sau khi tải/giải nén gói dataset. Link và SHA-256 của gói ở ../release-manifest.json. Không dùng bản báo cáo nhẹ này làm --output để validate dataset.
''', encoding='utf-8')
    meta = {'status': 'packaged_locally_not_published_yet', 'tag': TAG, 'asset_name': NAME, 'sha256': digest, 'bytes': archive.stat().st_size,
            'expected_release_url': f'https://github.com/{REPOSITORY}/releases/tag/{TAG}',
            'expected_download_url': f'https://github.com/{REPOSITORY}/releases/download/{TAG}/{NAME}',
            'main_run_count': 24, 'auxiliary_run_count': 1, 'core_dataset_manifest': 'gd5-prep-v1/dataset-manifest.json'}
    write(published / 'release-manifest.json', meta)
    print(json.dumps(meta, ensure_ascii=False))


def session():
    result = subprocess.run(['git', '-C', str(ROOT), 'credential', 'fill'], input='protocol=https\nhost=github.com\n\n', text=True,
                            capture_output=True, env={**os.environ, 'GIT_TERMINAL_PROMPT': '0'}, check=True)
    credential = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    if not credential.get('password'):
        raise ValueError('GitHub credential unavailable')
    s = requests.Session()
    s.headers.update({'Authorization': 'Bearer ' + credential['password'], 'Accept': 'application/vnd.github+json',
                      'X-GitHub-Api-Version': '2026-03-10', 'User-Agent': 'kernel-notes-gd5-publisher'})
    return s


def api(s, method, path, **kwargs):
    r = s.request(method, f'https://api.github.com/repos/{REPOSITORY}' + path, timeout=60, **kwargs)
    if not r.ok:
        raise RuntimeError(f'GitHub API {method} {path}: HTTP {r.status_code}; ' + r.json().get('message', 'request failed'))
    return r.json()


def publish():
    meta_path = PREP / 'published/release-manifest.json'
    meta = read(meta_path)
    archive = DELIVERY / NAME
    if sha(archive) != meta['sha256']:
        raise ValueError('Package changed since packaging')
    s = session()
    commit = subprocess.check_output(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], text=True).strip()
    api(s, 'GET', '/commits/' + commit)
    marker = 'GD5_DATASET_SHA256=' + meta['sha256']
    existing = s.get(f'https://api.github.com/repos/{REPOSITORY}/releases/tags/{TAG}', timeout=30)
    if existing.status_code == 404:
        release = api(s, 'POST', '/releases', json={'tag_name': TAG, 'target_commitish': commit, 'name': 'GĐ5: dữ liệu chuẩn hóa và cửa sổ v1',
             'body': '24 case chính, 3.085.301 sự kiện; T10/R5/R10/R30 và nhãn riêng. Kèm một bộ quản trị hợp lệ đã biết ngoài cohort. Chưa có detector/điểm phát hiện.\n\n' + marker,
             'draft': True, 'prerelease': False})
    else:
        existing.raise_for_status()
        release = existing.json()
        if marker not in release.get('body', ''):
            raise ValueError('Existing release has a different dataset marker; refusing to overwrite')
    for path in (archive, DELIVERY / (NAME + '.sha256')):
        assets = api(s, 'GET', f'/releases/{release["id"]}/assets')
        match = next((a for a in assets if a['name'] == path.name), None)
        if match:
            if match.get('state') != 'uploaded' or match['size'] != path.stat().st_size or match.get('digest') != 'sha256:' + sha(path):
                raise ValueError('Existing asset differs or is incomplete; retained for review: ' + path.name)
            print('Verified existing asset ' + path.name, flush=True)
            continue
        upload = release['upload_url'].split('{', 1)[0]
        if urlparse(upload).scheme != 'https' or urlparse(upload).netloc != 'uploads.github.com':
            raise ValueError('Unexpected upload host')
        print('Uploading ' + path.name + f' ({path.stat().st_size} bytes)', flush=True)
        with path.open('rb') as f:
            response = s.post(upload, params={'name': path.name}, data=f, headers={'Content-Type': 'application/octet-stream', 'Content-Length': str(path.stat().st_size)}, timeout=(20, 600))
        if not response.ok:
            raise RuntimeError(f'Upload failed HTTP {response.status_code}; draft retained')
        asset = response.json()
        if asset['size'] != path.stat().st_size or asset.get('digest') != 'sha256:' + sha(path):
            raise ValueError('GitHub asset digest mismatch')
        print('Server SHA-256 verified: ' + path.name, flush=True)
    release = api(s, 'PATCH', f'/releases/{release["id"]}', json={'draft': False})
    assets = api(s, 'GET', f'/releases/{release["id"]}/assets')
    meta.update({'status': 'published', 'release_url': release['html_url'], 'release_id': release['id'], 'source_commit': commit,
                 'assets': [{k: a[k] for k in ('name', 'size', 'digest', 'browser_download_url')} for a in assets]})
    write(meta_path, meta)
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('package', 'publish'))
    command = parser.parse_args().command
    package() if command == 'package' else publish()
