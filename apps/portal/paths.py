"""Centralized path & data-injection resolver for the unified CareBridge repo."""
from __future__ import annotations

import json
import os
from pathlib import Path

PORTAL_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PORTAL_ROOT.parents[1]
CONFIG_DIR = PORTAL_ROOT / 'config'
MODULES_ROOT = REPO_ROOT / 'modules'
DATA_ROOT = REPO_ROOT / 'data'
DATASETS_ROOT = DATA_ROOT / 'datasets'
RUNTIMES_ROOT = DATA_ROOT / 'runtime'
NODE_MODULES_DIR = REPO_ROOT / 'node_modules'

CAREMEMORY_DIR = MODULES_ROOT / 'carememory'
HEALTH_PLAN_DIR = MODULES_ROOT / 'health-plan'
PLANTCOG_DIR = MODULES_ROOT / 'plantcog'
RHYTHM_DIR = MODULES_ROOT / 'rhythm-hand-heal'


def read_json(path: Path | str):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def app_config() -> dict:
    path = CONFIG_DIR / 'app.json'
    if path.is_file():
        return read_json(path)
    return {'default_dataset': 'wang-grandma-v2.1', 'default_instance': 'default', 'default_port': 8760}


def dataset_dir(dataset: str | Path | None = None) -> Path:
    """Resolve active static dataset directory via arg -> CAREBRIDGE_DATASET_DIR -> CAREBRIDGE_DATASET -> app.json."""
    if dataset is not None:
        candidate = Path(dataset)
        if candidate.is_absolute() or (REPO_ROOT / candidate).is_dir():
            return candidate.resolve() if candidate.is_absolute() else (REPO_ROOT / candidate).resolve()
        return (DATASETS_ROOT / str(dataset)).resolve()
    env_dir = os.environ.get('CAREBRIDGE_DATASET_DIR', '').strip()
    if env_dir:
        p = Path(env_dir)
        return p.resolve() if p.is_absolute() else (REPO_ROOT / p).resolve()
    name = os.environ.get('CAREBRIDGE_DATASET', '').strip() or app_config().get('default_dataset', 'wang-grandma-v2.1')
    return (DATASETS_ROOT / name).resolve()


def dataset_config(dataset: str | Path | None = None) -> dict:
    root = dataset_dir(dataset)
    meta_path = root / 'dataset.json'
    if not meta_path.is_file():
        raise ValueError(f'Dataset metadata missing: {meta_path}')
    return read_json(meta_path)


def dataset_source_dir(dataset: str | Path | None = None) -> Path:
    root = dataset_dir(dataset)
    meta = dataset_config(root)
    return (root / meta.get('source_dir', 'source')).resolve()


def plantcog_seed_dir(dataset: str | Path | None = None) -> Path:
    root = dataset_dir(dataset)
    meta = dataset_config(root)
    return (root / meta.get('plantcog_seed_dir', 'plantcog_seed')).resolve()


def runtime_dir(instance: str | Path | None = None) -> Path:
    """Resolve active mutable runtime directory via arg -> CAREBRIDGE_RUNTIME_DIR -> CAREBRIDGE_INSTANCE -> app.json."""
    if instance is not None:
        candidate = Path(instance)
        if candidate.is_absolute():
            return candidate.resolve()
        # Accept either a bare instance name ("default") or a relative path inside data/runtime.
        if '/' in str(instance) or '\\' in str(instance):
            return (REPO_ROOT / candidate).resolve()
        return (RUNTIMES_ROOT / str(instance)).resolve()
    env_dir = os.environ.get('CAREBRIDGE_RUNTIME_DIR', '').strip()
    if env_dir:
        p = Path(env_dir)
        return p.resolve() if p.is_absolute() else (REPO_ROOT / p).resolve()
    name = os.environ.get('CAREBRIDGE_INSTANCE', '').strip() or app_config().get('default_instance', 'default')
    return (RUNTIMES_ROOT / name).resolve()


def canonical_resident_id(dataset: str | Path | None = None) -> str:
    return dataset_config(dataset)['canonical_resident_id']


def workspace_path(relative: str | Path) -> Path:
    result = (REPO_ROOT / relative).resolve()
    if not result.is_relative_to(REPO_ROOT):
        raise ValueError(f'Path outside workspace: {relative}')
    return result


def read_env_file(env_path: Path | str | None = None) -> dict[str, str]:
    """Parse a simple KEY=VALUE .env file without mutating os.environ."""
    path = Path(env_path) if env_path is not None else (REPO_ROOT / '.env')
    if not path.is_file():
        return {}
    parsed: dict[str, str] = {}
    for raw_line in path.read_text(encoding='utf-8-sig').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith('export '):
            line = line[7:].strip()
        if '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        if not key:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        elif ' #' in value:
            value = value.split(' #', 1)[0].strip()
        parsed[key] = value
    return parsed


def load_root_env(env_path: Path | str | None = None) -> dict[str, str]:
    """Load missing keys from repo-root .env into os.environ without overriding existing env vars."""
    loaded: dict[str, str] = {}
    for key, value in read_env_file(env_path).items():
        if key not in os.environ:
            os.environ[key] = value
            loaded[key] = value
    return loaded
