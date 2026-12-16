# -*- coding: utf-8 -*-
import os


def read_dotenv():
    """Read key=value pairs directly from workspace .env."""
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    env_path = os.path.join(repo_root, '.env')
    if not os.path.isfile(env_path):
        return {}
    try:
        from dotenv import dotenv_values
        return {k: (v or '') for k, v in dotenv_values(env_path).items() if k}
    except ImportError:
        pass
    parsed = {}
    with open(env_path, 'r', encoding='utf-8') as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            if line.startswith('export '):
                line = line[7:].strip()
            key, val = line.split('=', 1)
            key, val = key.strip(), val.strip()
            if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
                val = val[1:-1]
            if key:
                parsed[key] = val
    return parsed


def _env_get(dotenv_vals, *keys, default=''):
    for key in keys:
        val = (dotenv_vals.get(key) or os.getenv(key) or '').strip()
        if val:
            return val
    return default


def _normalize_base_url(url):
    cleaned = (url or '').strip().rstrip('/')
    if cleaned.endswith('/v1'):
        cleaned = cleaned[:-3].rstrip('/')
    return cleaned


def get_anthropic_config():
    """Fetch Anthropic base URL, API key, and model dynamically from .env."""
    dotenv_vals = read_dotenv()
    return {
        'base_url': _normalize_base_url(
            _env_get(dotenv_vals, 'MOM_AI_BASE_URL', 'ANTHROPIC_BASE_URL', default='https://api.anthropic.com')
        ),
        'api_key': _env_get(dotenv_vals, 'MOM_AI_API_KEY', 'ANTHROPIC_API_KEY', default=''),
        'model': _env_get(
            dotenv_vals,
            'MOM_AI_MODEL',
            'ANTHROPIC_DEFAULT_MODEL',
            'ANTHROPIC_MODEL',
            'CLAUDE_MODEL',
            default='claude-haiku-4-5',
        ),
    }


def get_sarvam_stt_config():
    """Fetch Sarvam live WebSocket STT configuration dynamically from .env."""
    dotenv_vals = read_dotenv()
    api_key = _env_get(dotenv_vals, 'SARVAM_API_KEY', default='')
    return {
        'provider': 'sarvam' if api_key else 'browser',
        'api_key': api_key,
        'model': _env_get(dotenv_vals, 'SARVAM_STT_MODEL', default='saaras:v4'),
        'language_code': _env_get(dotenv_vals, 'SARVAM_STT_LANGUAGE', default='unknown'),
        'mode': _env_get(dotenv_vals, 'SARVAM_STT_MODE', default='transcribe'),
    }
