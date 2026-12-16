# -*- coding: utf-8 -*-
import json
import logging
import re
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from odoo import _
from .config import get_anthropic_config

_logger = logging.getLogger(__name__)

_HTTP_SESSION = requests.Session()
_HTTP_SESSION.headers.update({
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
        'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    ),
    'Content-Type': 'application/json',
})
_RETRY_ADAPTER = HTTPAdapter(max_retries=Retry(total=2, connect=2, backoff_factor=0.5))
_HTTP_SESSION.mount('https://', _RETRY_ADAPTER)
_HTTP_SESSION.mount('http://', _RETRY_ADAPTER)


def parse_json_dict(raw_text):
    """Parse JSON object from LLM output, stripping optional code fences."""
    text = (raw_text or '').strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text, flags=re.IGNORECASE)
        text = re.sub(r'\s*```$', '', text)
        text = text.strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r'\{[\s\S]*\}', text)
        if not match:
            raise ValueError('AI response did not contain a valid JSON object.')
        parsed = json.loads(match.group(0))

    if not isinstance(parsed, dict):
        raise ValueError('AI response JSON must be an object.')
    return parsed


def call_anthropic_messages(cfg, system_prompt, user_prompt, max_tokens=1400, temperature=0.25):
    """Dispatch completion request to Anthropic /v1/messages endpoint."""
    endpoint = f"{cfg['base_url']}/v1/messages"
    headers = {
        'x-api-key': cfg['api_key'],
        'anthropic-version': '2023-06-01',
        'Content-Type': 'application/json',
    }
    payload = {
        'model': cfg['model'],
        'system': system_prompt,
        'messages': [{'role': 'user', 'content': user_prompt}],
        'max_tokens': max_tokens,
        'temperature': temperature,
    }
    resp = _HTTP_SESSION.post(endpoint, json=payload, headers=headers, timeout=(10, 45))
    if resp.status_code != 200:
        _logger.warning('MOM AI HTTP %s from %s: %s', resp.status_code, endpoint, resp.text)
        raise ValueError(f'AI API returned HTTP {resp.status_code}: {resp.text[:250]}')
    data = resp.json()
    blocks = data.get('content') or []
    text_parts = [b.get('text', '') for b in blocks if isinstance(b, dict) and b.get('type') == 'text']
    return '\n'.join(text_parts).strip()


def execute_json_prompt(_env, system_prompt, user_prompt):
    """Load config from .env, invoke Anthropic API, and return (parsed_dict, error_str)."""
    cfg = get_anthropic_config()
    if not cfg['api_key']:
        return None, _('MOM AI API key is not configured in .env (MOM_AI_API_KEY / ANTHROPIC_API_KEY).')
    _logger.info('MOM AI request using model=%s base_url=%s', cfg['model'], cfg['base_url'])
    try:
        raw_reply = call_anthropic_messages(cfg, system_prompt, user_prompt)
        return parse_json_dict(raw_reply), None
    except requests.RequestException as exc:
        _logger.exception('Network error during MOM AI request')
        return None, _('Could not reach AI service: %s', str(exc))
    except Exception as exc:
        _logger.exception('Error during MOM AI request')
        return None, str(exc)
