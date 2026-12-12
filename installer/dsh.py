"""DSH source adapter: validate bundles and hand off native lifecycle ownership.

No profile discovery, credential access, profile writes, or activation is performed.
Source verification is deliberately not adaptation delivery/verification evidence.
"""
from __future__ import annotations

import json
from pathlib import Path

from .core import Conflict, digest, regular_bytes
from .shared import DSH_PLUGINS, inventory
from .state import component_keys, reconcile_state

# Explicit source boundary: linked-directory installs do not apply npm's files filter.
SOURCE_FILES = {
    'activity-analytics': {
        'README.md', 'build-client.mjs', 'client.js', 'client.template.js',
        'client.test.mjs', 'cordis.patch.yml', 'delivery.test.mjs', 'host.test.mjs',
        'icon.svg', 'index.js', 'outbox.js', 'outbox.test.mjs', 'package.json',
        'store.js', 'private-ui.js', 'store.test.mjs', 'time.js', 'time.test.mjs', 'localization.test.mjs',
        'locale/en.json', 'locale/ru.json',
    },
    'message-time': {
        'cordis.patch.yml', 'icon.svg', 'index.js', 'package.json', 'test.mjs', 'schema-fixture.mjs', 'README.md',
        'locale/en.json', 'locale/ru.json',
    },
    'session-collaboration': {
        'index.js', 'core.js', 'core.test.js', 'selftest.js', 'package.json',
        'tasks.js', 'storage.js', 'wait-many.js', 'tasks.test.js', 'wait-many.test.js', 'index.test.js',
        'lifecycle-management.js', 'lifecycle-reads.js', 'lifecycle-management.test.js',
        'model-selection.js', 'model-selection.test.js', 'tool-surface.js', 'tool-surface.test.js', 'title-creation.test.js',
        'cordis.patch.yml', 'README.md', 'icon.svg', 'locale/en.json', 'locale/ru.json',
    },
    'secrets-vault': {
        'README.md', 'backend.test.mjs', 'client.js', 'client.template.js',
        'build-client.mjs', 'localization.test.mjs', 'lifecycle.test.mjs', 'test-effects.mjs', 'clipboard.js',
        'clipboard.test.mjs', 'cordis.patch.yml', 'host.test.mjs', 'icon.svg',
        'index.js', 'legacy-guard.test.mjs', 'operations.js', 'operations.test.mjs', 'package.json',
        'recovery-host.test.mjs', 'recovery-store.js', 'recovery-ui.test.mjs',
        'recovery.test.mjs', 'recovery-durability.test.mjs', 'modal-requests.test.mjs', 'tool-diagnostics.test.mjs',
        'ssh-askpass', 'ssh-askpass.cjs', 'private-ui.js', 'ui-contract.test.mjs',
        'discovery-benchmark.mjs', 'http-synthetic.test.mjs', 'ssh-synthetic.test.mjs', 'tool-contract.test.mjs',
        'vault-store.js', 'core/index.js', 'core/core.test.mjs', 'core/ownership.test.mjs', 'core/README.md',
        'locale/en.json', 'locale/ru.json',
    },
}


def plugin_sources(document: dict) -> dict[str, str]:
    """Validate the exact plugin rows without preflighting other adapters."""
    try:
        rows = document['components']['plugins']
    except (TypeError, KeyError) as error:
        raise Conflict('The DSH plugin inventory requires an installer update.') from error
    expected = {name: {'source': path, 'delivery': 'pending', 'verification': 'pending'}
                for name, path in DSH_PLUGINS.items()}
    if rows != expected:
        raise Conflict('The DSH plugin inventory requires an installer update.')
    return {name: row['source'] for name, row in rows.items()}


class DSH:
    def __init__(self, root: Path, home: Path, *, surface: str | None = None):
        self.root = Path(root).resolve()
        self.home = Path(home)  # Selection metadata only; never read or written.
        self.surface = surface

    def _bundle(self, name: str, source: str) -> tuple[dict, dict, set[str]]:
        directory = self.root / source
        if directory.resolve() != directory:
            raise Conflict(f'Unexpected DSH source alias: {directory}')
        expected = SOURCE_FILES[name]
        present = set()
        # Inspect metadata first: do not open unknown/private files or symlinks.
        for path in directory.rglob('*'):
            relative = path.relative_to(directory).as_posix()
            if path.is_symlink():
                raise Conflict(f'Unexpected DSH source symlink: {path}')
            if path.is_dir():
                if relative not in ({'locale', 'core'} if name == 'secrets-vault' else {'locale'}):
                    raise Conflict(f'Unexpected DSH source directory: {path}')
            elif relative not in expected or not path.is_file():
                raise Conflict(f'Unexpected DSH source: {path}')
            else:
                present.add(relative)
        if missing := expected - present:
            raise Conflict(f'Missing DSH payload in {name}: {", ".join(sorted(missing))}')
        try:
            manifest_bytes = regular_bytes(directory / 'package.json')
            manifest = json.loads(manifest_bytes)
        except (ValueError, TypeError) as error:
            raise Conflict(f'Invalid DSH package manifest: {name}') from error
        if (not isinstance(manifest, dict) or manifest.get('name') != f'@mainframe/{name}'
                or not isinstance(manifest.get('version'), str)):
            raise Conflict(f'Invalid DSH package identity: {name}')
        dsh = manifest.get('dsh')
        bundle = dsh.get('bundle') if isinstance(dsh, dict) else None
        if not isinstance(bundle, dict) or bundle.get('patch') != './cordis.patch.yml':
            raise Conflict(f'Invalid DSH bundle patch declaration: {name}')
        patterns = manifest.get('files')
        if not isinstance(patterns, list) or not patterns:
            raise Conflict(f'Missing DSH package files declaration: {name}')
        covered = set()
        for pattern in patterns:
            if not isinstance(pattern, str) or Path(pattern).is_absolute() or '..' in Path(pattern).parts:
                raise Conflict(f'Unsafe DSH payload declaration: {name}')
            matches = list(directory.glob(pattern))
            if not matches or any(p.relative_to(directory).as_posix() not in expected for p in matches):
                raise Conflict(f'Missing DSH payload declaration: {name}: {pattern}')
            covered.update(p.relative_to(directory).as_posix() for p in matches)
        development = {'package.json', 'build-client.mjs', 'client.template.js', 'time.js', 'outbox.js', 'core/README.md', 'test-effects.mjs', 'schema-fixture.mjs', 'discovery-benchmark.mjs'}
        if name in {'activity-analytics', 'message-time', 'secrets-vault'}:
            development.add('README.md')
        runtime = {item for item in expected if item not in development and not item.endswith(('.test.js', '.test.mjs')) and item != 'test.mjs'}
        if extra := covered - runtime:
            raise Conflict(f'Unexpected DSH runtime payload in {name}: {", ".join(sorted(extra))}')
        if missing := runtime - covered:
            raise Conflict(f'Incomplete DSH runtime payload in {name}: {", ".join(sorted(missing))}')
        if 'private-ui.js' in runtime:
            if regular_bytes(directory / 'private-ui.js') != regular_bytes(directory.parent / 'private-ui.mjs'):
                raise Conflict(f'Stale DSH private UI admission module in {name}; run its build-client.mjs.')
        if name == 'secrets-vault' and not (directory / 'ssh-askpass').stat().st_mode & 0o111:
            raise Conflict('DSH vault ssh-askpass must remain executable.')
        requirements = ['Install through the native profile package manager; source execution needs DSH_PROFILE_DIR or an explicit profileDirectory override.'] if name in {'activity-analytics', 'secrets-vault'} else []
        if name == 'activity-analytics':
            requirements.append('The DSH Host runtime must expose usable node:sqlite.')
        if name == 'secrets-vault':
            requirements.append('The packaged Vault uses the DSH Host Node runtime with node:crypto.')
        hashes = {item: digest(manifest_bytes if item == 'package.json' else regular_bytes(directory / item))
                  for item in sorted(expected)}
        report = {
            'source': source, 'package': manifest['name'], 'version': manifest['version'],
            'source_target': str(directory),
            'install_target': None,
            'packaging': 'Run install.py dsh package; install the resulting persistent .tgz archives, not source links.',
            'source_files': hashes,
            'requirements': requirements,
            'handoff': {'tool': 'plugin_manager', 'actions': ['list_bundles', 'install_bundle'],
                        'target': None, 'requires': 'Build independent .tgz packages first.'},
        }
        return report, manifest, runtime

    def plan(self):
        source = inventory(self.root, 'dsh')
        bundles = {}
        for name, path in plugin_sources(source).items():
            bundles[name], _, _ = self._bundle(name, path)
        pending = {
            component: ('Use plugin_manager after checking the selected profile and required configuration; '
                        'then verify native activation separately.' if component[0] == 'plugins' else
                        'No DSH mapping implemented by this source-plugin adapter; assign native adaptation separately.')
            for component in component_keys(source)
        }
        state = reconcile_state(source, {}, {'product': 'dsh', 'surface': self.surface},
                                unchanged=False, pending=pending)
        return [], {
            'product': 'dsh', 'mode': 'source-plugin-handoff', 'surface': self.surface,
            'verification_scope': 'repository-source-only',
            'source_verified': True, 'profile_verified': False,
            'source_checks': ['exact file boundary', 'package identity and manifest shape',
                              'exact declared runtime payload', 'source hashes'],
            'composition_verified': False,
            'changes': [], 'bundles': bundles, 'state': state,
            'limitations': [
                'No profile inspected or changed; existing linked installations remain untouched.',
                'Patch syntax/semantics and target-local configuration require native review before activation.',
                'apply/enable/disable/uninstall/recover belong to the native plugin_manager, not this adapter.',
                'Package presence is not native discovery, activation, rendered UI, or credential-runtime verification.',
            ],
        }
