"""Assemble tested Companion installers from main. Requires an authenticated GitHub CLI."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

WORKFLOWS = ('artwork', 'backend', 'companion', 'deployment', 'desktop', 'firmware', 'studio')
WINDOWS = 'SvinkaCompanion-Setup.exe'
LINUX = 'SvinkaCompanion-linux-x86_64.tar.gz'


def gh(*args):
    return subprocess.check_output(['gh', *args], text=True).strip()


def select_run(runs, sha, workflow):
    eligible = [r for r in runs if r['head_sha'] == sha and r['head_branch'] == 'main'
                and r['event'] == 'push' and r['path'] == f'.github/workflows/{workflow}-ci.yml']
    if not eligible:
        raise ValueError(f'Missing {workflow} push checks for this main commit')
    latest = max(eligible, key=lambda r: r['id'])
    if latest['conclusion'] != 'success' or latest['status'] != 'completed':
        raise ValueError(f'{workflow} CI is pending or unsuccessful. Check run {latest["id"]}')
    return latest['id']


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def manifest(directory, sha, runs):
    if any(not (directory / name).stat().st_size for name in (WINDOWS, LINUX)):
        raise ValueError('An installer is empty')
    checksum = (directory / (WINDOWS + '.sha256')).read_text('ascii').strip().lower()
    if checksum != digest(directory / WINDOWS) + '  ' + WINDOWS.lower():
        raise ValueError('Windows checksum mismatch')
    (directory / 'SHA256SUMS.txt').write_text(''.join(
        f'{digest(directory / name)}  {name}\n' for name in (WINDOWS, LINUX)), encoding='ascii')
    (directory / 'build.json').write_text(json.dumps(
        {'version': '1.0.0-rc.1', 'commit': sha, 'runs': runs}, indent=2) + '\n', encoding='ascii')


def assemble(sha, repo, output):
    if not re.fullmatch(r'[0-9a-f]{40}', sha) or not re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
        raise ValueError('Expected a full commit SHA and owner/repository')
    if output.exists():
        raise ValueError('Choose a new output directory')
    runs = {}
    for workflow in WORKFLOWS:
        url = (f'repos/{repo}/actions/workflows/{workflow}-ci.yml/runs'
               f'?event=push&branch=main&head_sha={sha}&per_page=20')
        runs[workflow] = select_run(json.loads(gh('api', url))['workflow_runs'], sha, workflow)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp) / 'candidate'
        folder.mkdir()
        for name in ('Windows', 'Linux-x86_64'):
            gh('run', 'download', str(runs['desktop']), '--repo', repo, '--dir', str(folder),
               '--name', f'SvinkaCompanion-{name}')
        if {p.name for p in folder.iterdir()} != {WINDOWS, WINDOWS + '.sha256', LINUX}:
            raise ValueError('Unexpected desktop artifacts')
        manifest(folder, sha, runs)
        folder.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('sha')
    parser.add_argument('--repo', default='gino23odar/desktop_companion')
    parser.add_argument('--output', type=Path, default=Path('dist/Svinka-1.0.0-rc.1'))
    args = parser.parse_args()
    assemble(args.sha, args.repo, args.output)
