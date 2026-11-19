"""Read-only input readiness and explicitly scoped, locked cloud import repair.

No function fetches data. ``prepare_cloud_daily_inputs`` requires the caller to
hold the updater's daily lock; general private-file validation stays unchanged.
"""
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat

from .market_data.acquisition_io import strict_json

SOURCE_ROLES = frozenset({
    'tw_source_dir', 'tw_prices_dir', 'tw_supplement_dir', 'tw_events_dir',
    'tw_extras_dir', 'tw_daily_dir', 'us_dir', 'us_etf_dir',
})
INPUT_ROLES = SOURCE_ROLES | frozenset({
    'configuration', 'cloud_import_root', 'market_data_credentials',
    'current_sources', 'us_metadata', 'us_etf_companion',
})
INPUT_ISSUE_CODES = frozenset({
    'configuration_invalid', 'source_directories_missing', 'file_missing',
    'file_unavailable', 'file_not_regular', 'file_symlink', 'file_hardlink',
    'file_owner_mismatch', 'file_permissions', 'directory_permissions',
    'invalid_json', 'invalid_credentials', 'credential_keys_missing',
    'invalid_source_identity', 'metadata_source_missing',
    'metadata_identity_mismatch', 'metadata_locator_invalid',
    'cloud_scope_violation', 'cloud_layout_invalid', 'owner_repair_denied',
    'repair_failed', 'file_changed', 'input_limit_exceeded', 'tw_history_incomplete',
    'provider_unavailable', 'provider_rejected', 'provider_invalid_payload',
})
_SEED = re.compile(r'(?:tw-(?:verification-source|prices|history-supplement|official-events|extras)-[A-Za-z0-9-]+|us-verification-[A-Za-z0-9-]+|us-etf-metadata)\Z')
_DAILY = re.compile(r'(?:US-(?:ETF-)?\d{4}-\d{2}-\d{2}(?:-reconcile-[A-Za-z0-9]+)?|TW-(?:EXTRAS-)?\d{4}-\d{2}-\d{2}(?:-fast)?|us-etf-metadata)\Z')
_MAX_ENTRIES = 200_000
_MAX_JSON = 40 * 1024 * 1024


class DailyInputError(ValueError):
    """A fixed public code and role, never a filename or provider diagnostic."""
    def __init__(self, code, role='configuration'):
        self.code = code if isinstance(code, str) and code in INPUT_ISSUE_CODES else 'configuration_invalid'
        self.role = role if isinstance(role, str) and role in INPUT_ROLES else 'configuration'
        super().__init__(self.code + ':' + self.role)


def _fail(code, role):
    raise DailyInputError(code, role)


def _path(value, role):
    if not isinstance(value, (str, Path)) or not str(value) or '\x00' in str(value):
        _fail('configuration_invalid', role)
    path = Path(value).absolute()
    if '..' in path.parts:
        _fail('cloud_scope_violation', role)
    for part in (path, *path.parents):
        if part.is_symlink():
            _fail('file_symlink', role)
    return path


def validate_cloud_input_layout(config):
    """Validate cloud scope before a caller creates or opens its daily lock."""
    if not isinstance(config, dict) or config.get('schema') != 'daily-update-v1':
        _fail('configuration_invalid', 'configuration')
    root = _path(config.get('cloud_import_root'), 'cloud_import_root')
    for name, child in (('state_dir', 'daily-update-state'), ('sync_root', 'daily-sources'), ('output_root', 'outputs')):
        if config.get(name) != str(root / child):
            _fail('cloud_layout_invalid', 'cloud_import_root')
    try:
        info = root.lstat()
    except OSError:
        _fail('file_missing', 'cloud_import_root')
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
        _fail('cloud_layout_invalid', 'cloud_import_root')
    return root


def _scoped(root, path, role):
    if not path.is_relative_to(root):
        _fail('cloud_scope_violation', role)
    rel = path.relative_to(root)
    if role == 'market_data_credentials':
        valid = rel == Path('market-data-credentials/keys.json')
    elif role == 'current_sources':
        valid = rel == Path('daily-update-state/current-sources.json')
    else:
        valid = bool(rel.parts) and bool(_SEED.fullmatch(rel.parts[0]))
        if rel.parts and rel.parts[0] == 'daily-sources':
            valid = len(rel.parts) >= 2 and bool(_DAILY.fullmatch(rel.parts[1]))
    if not valid:
        _fail('cloud_scope_violation', role)


def _can_change_owner():
    return os.geteuid() == 0


class _Inputs:
    def __init__(self, config, *, repair=False):
        self.config, self.repair = config, repair
        self.root = validate_cloud_input_layout(config) if 'cloud_import_root' in config else None
        if repair and self.root is None:
            _fail('cloud_layout_invalid', 'cloud_import_root')
        self.entries = {}
        self.locators = {}

    def private_required(self, role, *, directory):
        # Local official-event JSON/HTML already uses a public regular-file
        # reader. Cloud imports harden the entire tree; private raw caches and
        # credentials always retain their existing strict file checks.
        return self.root is not None or not (directory or role == 'tw_events_dir')

    def add(self, value, role, *, directory=None):
        path = _path(value, role)
        if self.root is not None:
            _scoped(self.root, path, role)
        try:
            info = path.lstat()
        except FileNotFoundError:
            _fail('file_missing', role)
        except OSError:
            _fail('file_unavailable', role)
        is_dir = stat.S_ISDIR(info.st_mode)
        if not (is_dir or stat.S_ISREG(info.st_mode)) or (directory is not None and directory != is_dir):
            _fail('file_not_regular', role)
        if not is_dir and info.st_nlink != 1:
            _fail('file_hardlink', role)
        private = self.private_required(role, directory=is_dir)
        if private and info.st_uid != os.getuid():
            if not self.repair:
                _fail('file_owner_mismatch', role)
            if not _can_change_owner():
                _fail('owner_repair_denied', role)
        if private and not self.repair and stat.S_IMODE(info.st_mode) & 0o077:
            _fail('directory_permissions' if is_dir else 'file_permissions', role)
        if len(self.entries) >= _MAX_ENTRIES:
            _fail('input_limit_exceeded', role)
        self.entries.setdefault(path, (role, info))
        return path

    def tree(self, value, role):
        root = self.add(value, role, directory=True)
        pending = [root]
        while pending:
            directory = pending.pop()
            try:
                with os.scandir(directory) as listing:
                    children = list(listing)
            except OSError:
                _fail('file_unavailable', role)
            for child in children:
                path = self.add(Path(directory) / child.name, role)
                if stat.S_ISDIR(self.entries[path][1].st_mode):
                    pending.append(path)
        return root

    def open(self, path):
        """Open beneath the anchored cloud directory, rejecting swapped ancestors."""
        role, expected = self.entries[path]
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
        directory_fd = None
        try:
            if self.root is None:
                fd = os.open(path, flags)
            else:
                directory_fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                parts = path.relative_to(self.root).parts
                for part in parts[:-1]:
                    next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory_fd)
                    os.close(directory_fd)
                    directory_fd = next_fd
                fd = os.open(parts[-1], flags, dir_fd=directory_fd)
        except OSError:
            _fail('file_unavailable', role)
        finally:
            if directory_fd is not None:
                os.close(directory_fd)
        info = os.fstat(fd)
        if (info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode), info.st_nlink) != (
            expected.st_dev, expected.st_ino, stat.S_IFMT(expected.st_mode), expected.st_nlink
        ):
            os.close(fd)
            _fail('file_changed', role)
        if not self.repair and self.private_required(role, directory=stat.S_ISDIR(info.st_mode)):
            if info.st_uid != os.getuid():
                os.close(fd)
                _fail('file_owner_mismatch', role)
            if stat.S_IMODE(info.st_mode) & 0o077:
                os.close(fd)
                _fail('directory_permissions' if stat.S_ISDIR(info.st_mode) else 'file_permissions', role)
        return fd

    def json(self, value, role):
        path = self.add(value, role, directory=False)
        fd = self.open(path)
        try:
            with os.fdopen(fd, 'rb') as stream:
                raw = stream.read(_MAX_JSON + 1)
            if len(raw) > _MAX_JSON:
                _fail('input_limit_exceeded', role)
            obj = strict_json(raw)
            if not isinstance(obj, dict):
                _fail('invalid_json', role)
            return obj
        except DailyInputError:
            raise
        except (ValueError, OSError):
            _fail('invalid_json', role)

    def sources(self):
        configured = self.config.get('sources')
        if not isinstance(configured, dict) or set(configured) - SOURCE_ROLES:
            _fail('configuration_invalid', 'configuration')
        pointer = _path(Path(self.config['state_dir']) / 'current-sources.json', 'current_sources')
        active = configured
        if pointer.exists():
            data = self.json(pointer, 'current_sources')
            active = data.get('sources')
            if data.get('schema') != 'daily-current-sources-v1' or not isinstance(active, dict) or set(active) - SOURCE_ROLES:
                _fail('configuration_invalid', 'current_sources')
        if any(not isinstance(active.get(key), str) or not active[key] for key in ('tw_source_dir', 'tw_prices_dir', 'us_dir')):
            _fail('source_directories_missing', 'configuration')
        groups = [active]
        # Existing configured trees can still be referenced by companion resolvers.
        if configured != active:
            groups.append({key: value for key, value in configured.items() if isinstance(value, str) and Path(value).exists()})
        seen_us = set()
        for group in groups:
            for role, value in group.items():
                root = self.tree(value, role)
                if role == 'tw_source_dir' and root.name == 'source' and root.parent.name.startswith('TW-'):
                    self.add(root.parent, role, directory=True)
                    quality = root.parent / 'daily-sync-quality.json'
                    if quality.exists() or quality.is_symlink():
                        self.json(quality, role)
            if group.get('tw_source_dir'):
                from .market_data.extras import resolve_tw_extras_dir
                extra = resolve_tw_extras_dir(group['tw_source_dir'], group.get('tw_extras_dir'))
                if extra is not None:
                    self.tree(extra, 'tw_extras_dir')
                    # During collection, ownership adoption has not happened yet.
                    # Content verification belongs to the read-only inspection pass.
                    if not self.repair:
                        from .market_data.extras import tw_extras_history_complete
                        if not tw_extras_history_complete(group['tw_source_dir'], extra, events_dir=group.get('tw_events_dir')):
                            _fail('tw_history_incomplete', 'tw_extras_dir')
                daily = Path(group.get('tw_daily_dir') or Path(group['tw_source_dir']).parent / 'daily')
                if daily.exists() or daily.is_symlink():
                    self.tree(daily, 'tw_daily_dir')
            us = group.get('us_dir')
            if us and us not in seen_us:
                self.us_dependencies(Path(us))
                seen_us.add(us)
        for role, filename in (('tw_source_dir', 'plan.json'), ('tw_prices_dir', 'identity.json'), ('us_dir', 'identity.json')):
            obj = self.json(Path(active[role]) / filename, role)
            if role != 'tw_prices_dir':
                try:
                    date.fromisoformat(obj['as_of'])
                except (ValueError, TypeError, KeyError):
                    _fail('invalid_source_identity', role)
        return active

    def us_dependencies(self, us):
        for candidate in (us.parent / 'us-etf-metadata', us.parent.parent / 'us-etf-metadata'):
            if candidate.exists() or candidate.is_symlink():
                self.tree(candidate, 'us_etf_companion')
                for path in candidate.glob('tickers-*.json'):
                    self.json(path, 'us_etf_companion')
        active_identity = self.json(us / 'identity.json', 'us_dir')
        try:
            active_as_of = date.fromisoformat(active_identity['as_of'])
        except (ValueError, TypeError, KeyError):
            _fail('invalid_source_identity', 'us_dir')
        self._us_metadata_overrides(us, active_as_of)
        pointer = us / 'metadata-source.json'
        if not (pointer.exists() or pointer.is_symlink()):
            return
        prior = self.json(pointer, 'us_metadata')
        try:
            metadata_date = date.fromisoformat(prior['as_of'])
            raw = prior['directory']
            if prior['schema'] != 'us-prior-metadata-source-v1' or not isinstance(raw, str) or '..' in Path(raw).parts:
                raise ValueError
        except (KeyError, ValueError, TypeError):
            _fail('metadata_locator_invalid', 'us_metadata')
        target = Path(raw)
        relocate = self.root is not None and not target.is_relative_to(self.root)
        if relocate:
            if not self.repair:
                _fail('metadata_locator_invalid', 'us_metadata')
            target = self.root / target.name
            if not _SEED.fullmatch(target.name) or not target.name.startswith('us-verification-'):
                _fail('metadata_locator_invalid', 'us_metadata')
        if not target.exists() and not target.is_symlink():
            _fail('metadata_source_missing', 'us_metadata')
        self.tree(target, 'us_metadata')
        identity = self.json(target / 'identity.json', 'us_metadata')
        if identity.get('schema') != 'us-raw-verification-v1' or identity.get('as_of') != metadata_date.isoformat():
            _fail('metadata_identity_mismatch', 'us_metadata')
        if metadata_date > active_as_of:
            _fail('metadata_identity_mismatch', 'us_metadata')
        if relocate:
            self.locators[pointer] = (prior, {**prior, 'directory': str(target)})

    def _us_metadata_overrides(self, us, active_as_of):
        override_path = us / 'metadata-overrides.json'
        if not (override_path.exists() or override_path.is_symlink()):
            return
        overrides = self.json(override_path, 'us_metadata')
        mapping = overrides.get('as_of_by_symbol')
        if overrides.get('schema') != 'us-metadata-overrides-v1' or not isinstance(mapping, dict):
            _fail('metadata_identity_mismatch', 'us_metadata')
        for symbol, stamp in mapping.items():
            if (not isinstance(symbol, str) or not symbol or len(symbol) > 128
                    or symbol in ('.', '..') or any(c.isspace() or not c.isprintable() for c in symbol)
                    or not isinstance(stamp, str)):
                _fail('metadata_identity_mismatch', 'us_metadata')
            try:
                parsed = date.fromisoformat(stamp)
            except ValueError:
                _fail('metadata_identity_mismatch', 'us_metadata')
            if parsed.isoformat() != stamp or parsed > active_as_of:
                _fail('metadata_identity_mismatch', 'us_metadata')
            digest = hashlib.sha256(symbol.encode()).hexdigest()
            detail = us / f'details-{digest}.json'
            absent = us / f'details-{digest}.absence.json'
            pos = detail.exists() or detail.is_symlink()
            neg = absent.exists() or absent.is_symlink()
            if pos and neg:
                _fail('metadata_identity_mismatch', 'us_metadata')
            if not pos and not neg:
                _fail('metadata_source_missing', 'us_metadata')
            self.json(detail if pos else absent, 'us_metadata')

    def credentials(self):
        keys = self.json(self.config.get('market_data_credentials'), 'market_data_credentials')
        for name in ('MASSIVE_API_KEY', 'FUGLE_API_KEY'):
            if name not in keys:
                _fail('credential_keys_missing', 'market_data_credentials')
            value = keys[name]
            if not isinstance(value, str) or not 0 < len(value) <= 1024 or any(not 33 <= ord(c) <= 126 for c in value):
                _fail('invalid_credentials', 'market_data_credentials')


def inspect_daily_inputs(config, *, refresh=True):
    """Return safe readiness fields without writes, repairs or network access."""
    issues = []
    source_ready = credential_valid = False
    active_sources = None
    try:
        graph = _Inputs(config)
        active_sources = graph.sources()
        source_ready = True
    except DailyInputError as exc:
        issues.append({'code': exc.code, 'role': exc.role})
    except (OSError, KeyError, TypeError, ValueError):
        issues.append({'code': 'configuration_invalid', 'role': 'configuration'})
    try:
        value = config.get('market_data_credentials')
        present = bool(value and Path(value).is_file())
    except (OSError, TypeError, ValueError):
        present = False
    if refresh:
        try:
            graph = _Inputs(config)
            graph.credentials()
            credential_valid = True
        except DailyInputError as exc:
            issues.append({'code': exc.code, 'role': exc.role})
        except (OSError, KeyError, TypeError, ValueError):
            issues.append({'code': 'configuration_invalid', 'role': 'market_data_credentials'})
    else:
        credential_valid = None  # Offline operation did not validate a provider key.
    try:
        configured = active_sources if active_sources is not None else config['sources']
        directories_present = all(isinstance(configured.get(key), str) and Path(configured[key]).is_dir()
                                  for key in ('tw_source_dir', 'tw_prices_dir', 'us_dir'))
    except (OSError, KeyError, TypeError, ValueError, AttributeError):
        directories_present = False
    return {'ready': not issues, 'issue_codes': issues,
            'source_directories_present': directories_present, 'source_inputs_ready': source_ready,
            'market_data_credentials_present': present, 'market_data_credentials_valid': credential_valid}


def _replace_locator(graph, path, original, updated):
    # The parent is opened through no-follow directory descriptors, like file repair.
    role = 'us_metadata'
    parent_fd = os.open(graph.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    temporary = '.input-preparation-' + secrets.token_hex(12)
    try:
        for part in path.parent.relative_to(graph.root).parts:
            next_fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
            os.close(parent_fd)
            parent_fd = next_fd
        fd = graph.open(path)
        with os.fdopen(fd, 'rb') as stream:
            if strict_json(stream.read(_MAX_JSON + 1)) != original:
                _fail('file_changed', role)
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=parent_fd)
        with os.fdopen(fd, 'wb') as stream:
            stream.write((json.dumps(updated, sort_keys=True) + '\n').encode())
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path.name, src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
    finally:
        try:
            os.unlink(temporary, dir_fd=parent_fd)
        except FileNotFoundError:
            pass
        os.close(parent_fd)


def prepare_cloud_daily_inputs(config, *, refresh=True):
    """Repair only validated cloud imports; caller MUST hold the daily lock.

    All dependency and filesystem checks precede mutations. Original evidence
    bytes stay unchanged; only verified metadata directory locators are rewritten.
    """
    graph = _Inputs(config, repair=True)
    try:
        if refresh:
            graph.credentials()
        graph.sources()
        # Re-open every inode before the first mutation, catching swapped entries.
        for path in graph.entries:
            fd = graph.open(path)
            os.close(fd)
        repairs = {'ownership': 0, 'permissions': 0, 'metadata_locators': 0}
        for path, (role, _) in graph.entries.items():
            fd = graph.open(path)
            try:
                info = os.fstat(fd)
                if (info.st_uid, info.st_gid) != (os.getuid(), os.getgid()):
                    os.fchown(fd, os.getuid(), os.getgid())
                    repairs['ownership'] += 1
                desired = 0o700 if stat.S_ISDIR(info.st_mode) else 0o600
                if stat.S_IMODE(info.st_mode) != desired:
                    os.fchmod(fd, desired)
                    repairs['permissions'] += 1
            finally:
                os.close(fd)
        for path, (original, updated) in graph.locators.items():
            _replace_locator(graph, path, original, updated)
            repairs['metadata_locators'] += 1
        result = inspect_daily_inputs(config, refresh=refresh)
        if not result['ready']:
            first = result['issue_codes'][0]
            _fail(first['code'], first['role'])
        return {'status': 'ready', 'repairs': repairs}
    except DailyInputError:
        raise
    except (OSError, ValueError, TypeError, KeyError):
        _fail('repair_failed', 'configuration')
