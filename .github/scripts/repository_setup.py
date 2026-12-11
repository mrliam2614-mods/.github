#!/usr/bin/env python3
"""Reconcile repository settings for projects that opt in through the bootstrap workflow."""
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

OWNER = 'mrliam2614-mods'
CONFIG = Path(__file__).resolve().parents[1] / 'rulesets'
BOOTSTRAP = '.github/workflows/repository-bootstrap.yml'
SETTINGS = {
    'default_branch': 'main',
    'allow_squash_merge': True,
    'allow_merge_commit': False,
    'allow_rebase_merge': False,
    'allow_auto_merge': True,
    'delete_branch_on_merge': False,
    'has_issues': True,
}
RULE_FILES = ('main-protection.json', 'dev-protection.json', 'branch-naming.json')


class APIError(RuntimeError):
    def __init__(self, method, path, status, message):
        self.status = status
        super().__init__(f'{method} {path}: HTTP {status}: {message}')


class GitHub:
    def __init__(self, token):
        self.token = token

    def request(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode('utf-8')
        request = Request('https://api.github.com' + path, data=data, method=method,
                          headers={'Authorization': 'Bearer ' + self.token,
                                   'Accept': 'application/vnd.github+json',
                                   'X-GitHub-Api-Version': '2022-11-28',
                                   'Content-Type': 'application/json',
                                   'User-Agent': 'mrliam2614-repository-setup'})
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except HTTPError as error:
            message = error.read().decode('utf-8', errors='replace')
            raise APIError(method, path, error.code, message) from None

    def get(self, path):
        return self.request('GET', path)

    def pages(self, path):
        separator = '&' if '?' in path else '?'
        page = 1
        while True:
            items = self.get(f'{path}{separator}per_page=100&page={page}')
            yield from items
            if len(items) < 100:
                return
            page += 1


def report(message):
    print(message, flush=True)
    summary = os.getenv('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as stream:
            stream.write(message + '\n\n')


def branch_sha(api, base, branch):
    try:
        return api.get(f'{base}/git/ref/heads/{quote(branch, safe="")}')['object']['sha']
    except APIError as error:
        if error.status == 404:
            return None
        raise


def ensure_branch(api, base, branch, source_sha):
    existing = branch_sha(api, base, branch)
    if existing:
        return existing
    try:
        api.request('POST', base + '/git/refs', {
            'ref': f'refs/heads/{branch}', 'sha': source_sha,
        })
    except APIError as error:
        # A concurrent bootstrap may have created the same branch.
        if error.status not in (409, 422):
            raise
        existing = branch_sha(api, base, branch)
        if not existing:
            raise
        return existing
    report(f'{base}: created {branch}.')
    return source_sha


def opted_in(api, base, branch):
    path = f'{base}/contents/{BOOTSTRAP}?ref={quote(branch, safe="")}'
    try:
        return api.get(path).get('type') == 'file'
    except APIError as error:
        if error.status == 404:
            return False
        raise


def matches_configuration(actual, wanted):
    """Ignore API-managed fields, but require the same rule and condition members."""
    if isinstance(wanted, dict):
        return isinstance(actual, dict) and all(
            key in actual and matches_configuration(actual[key], value)
            for key, value in wanted.items()
        )
    if isinstance(wanted, list):
        if not isinstance(actual, list) or len(actual) != len(wanted):
            return False
        remaining = list(actual)
        for expected in wanted:
            for index, item in enumerate(remaining):
                if matches_configuration(item, expected):
                    remaining.pop(index)
                    break
            else:
                return False
        return True
    return actual == wanted


def reconcile_rules(api, base):
    path = base + '/rulesets'
    existing = list(api.pages(path + '?includes_parents=false'))
    for filename in RULE_FILES:
        wanted = json.loads((CONFIG / filename).read_text(encoding='utf-8'))
        candidates = [rule for rule in existing if rule['name'] == wanted['name']]
        if len(candidates) > 1:
            raise RuntimeError(f'Duplicate ruleset name: {wanted["name"]}')
        if not candidates:
            api.request('POST', path, wanted)
            report(f'{base}: created {wanted["name"]}.')
            continue
        rule_path = f'{path}/{candidates[0]["id"]}'
        actual = api.get(rule_path)
        if not matches_configuration(actual, wanted):
            api.request('PUT', rule_path, wanted)
            report(f'{base}: updated {wanted["name"]}.')


def reconcile(api, repo, private_rulesets):
    name = repo['full_name']
    if repo['owner']['login'].lower() != OWNER or repo['name'].lower() == '.github':
        return
    if repo.get('archived') or repo.get('disabled') or repo.get('fork'):
        return
    base = '/repos/' + name
    if not opted_in(api, base, repo['default_branch']):
        return
    current = api.get(base)
    if current.get('permissions', {}).get('admin') is False:
        raise RuntimeError(f'{name}: administration permission is required.')
    source = branch_sha(api, base, current['default_branch'])
    if not source:
        raise RuntimeError(f'{name}: default branch has no commit.')
    main_sha = ensure_branch(api, base, 'main', source)
    ensure_branch(api, base, 'DEV', main_sha)
    changes = {key: value for key, value in SETTINGS.items() if current.get(key) != value}
    if changes:
        api.request('PATCH', base, changes)
        report(f'{name}: updated repository settings.')
    if current['visibility'] != 'public' and not private_rulesets:
        report(f'{name}: configured; branch rules deferred until the repository is public or private rulesets are enabled.')
        return
    reconcile_rules(api, base)
    report(f'{name}: configuration current.')


def main():
    if os.getenv('GITHUB_REPOSITORY', '').lower() != f'{OWNER}/.github':
        raise RuntimeError('Run this workflow from the organization .github repository.')
    token = os.getenv('REPO_SETUP_TOKEN', '').strip()
    if not token:
        raise RuntimeError('The REPO_SETUP_TOKEN repository secret is missing.')
    api = GitHub(token)
    private_rulesets = os.getenv('PRIVATE_RULESETS', '').lower() == 'true'
    failures = []
    for repo in api.pages(f'/orgs/{OWNER}/repos?type=all'):
        try:
            reconcile(api, repo, private_rulesets)
        except (RuntimeError, OSError, ValueError) as error:
            failures.append(repo['full_name'])
            print(f'ERROR: {error}', file=sys.stderr)
    if failures:
        raise RuntimeError('Repository setup incomplete: ' + ', '.join(failures))


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, ValueError) as error:
        print(f'ERROR: {error}', file=sys.stderr)
        sys.exit(1)
