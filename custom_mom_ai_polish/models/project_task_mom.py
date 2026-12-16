# -*- coding: utf-8 -*-
from odoo import api, models, _
from odoo.exceptions import UserError
from ..services.anthropic_client import execute_json_prompt
from ..services.config import get_sarvam_stt_config
from ..services.mom_prompts import (
    ALLOWED_POLISH_FIELDS,
    build_polish_prompts,
    build_smart_fill_prompts,
)


class ProjectTaskMOM(models.Model):
    _inherit = 'project.task.mom'

    @api.model
    def get_stt_config(self):
        """Return live STT provider configuration from .env (Sarvam if key set, else browser)."""
        return get_sarvam_stt_config()

    @api.model
    def polish_mom_fields(self, fields_payload, tone='professional', context_info=None):
        """Lightly polish one or more MOM text fields and return structured result."""
        if not isinstance(fields_payload, dict):
            return {'success': False, 'error': _('Invalid request payload.')}

        clean_payload = {
            k: v.strip()
            for k, v in fields_payload.items()
            if k in ALLOWED_POLISH_FIELDS and isinstance(v, str) and v.strip()
        }
        if not clean_payload:
            return {'success': False, 'error': _('Please write some notes before polishing with AI.')}

        system_prompt, user_prompt = build_polish_prompts(clean_payload, context_info)
        parsed, err = execute_json_prompt(self.env, system_prompt, user_prompt)
        if err:
            return {'success': False, 'error': err}

        polished = {
            key: parsed[key].strip()
            for key in clean_payload
            if key in parsed and isinstance(parsed[key], str) and parsed[key].strip()
        }
        if not polished:
            return {'success': False, 'error': _('AI response did not include any polished fields.')}
        return {'success': True, 'polished': polished}

    @api.model
    def smart_fill_mom_from_notes(self, raw_notes, available_users=None, context_info=None):
        """Logically organize and professionally fill MOM title, attendees, discussion, decisions, and next steps."""
        if not isinstance(raw_notes, str) or not raw_notes.strip():
            return {'success': False, 'error': _('Please write or speak a meeting description first.')}

        system_prompt, user_prompt = build_smart_fill_prompts(raw_notes, available_users, context_info)
        parsed, err = execute_json_prompt(self.env, system_prompt, user_prompt)
        if err:
            return {'success': False, 'error': err}

        valid_user_ids = {
            int(u['id'])
            for u in (available_users or [])
            if isinstance(u, dict) and u.get('id')
        }
        matched_attendees = []
        raw_attendees = parsed.get('attendee_ids') or []
        if isinstance(raw_attendees, list):
            for uid in raw_attendees:
                try:
                    uid_int = int(uid)
                except (TypeError, ValueError):
                    continue
                if uid_int in valid_user_ids and uid_int not in matched_attendees:
                    matched_attendees.append(uid_int)

        data = {
            'name': (parsed.get('name') or '').strip() if isinstance(parsed.get('name'), str) else '',
            'key_discussion': (parsed.get('key_discussion') or '').strip() if isinstance(parsed.get('key_discussion'), str) else '',
            'decisions': (parsed.get('decisions') or '').strip() if isinstance(parsed.get('decisions'), str) else '',
            'action_items': (parsed.get('action_items') or '').strip() if isinstance(parsed.get('action_items'), str) else '',
            'attendee_ids': matched_attendees,
        }
        if not any([data['name'], data['key_discussion'], data['decisions'], data['action_items'], data['attendee_ids']]):
            return {'success': False, 'error': _('AI could not extract MOM details from the provided notes.')}
        return {'success': True, 'data': data}

    def action_ai_polish_all(self):
        """Backend form button handler to polish all populated MOM fields on a record."""
        for rec in self:
            payload = {
                'key_discussion': rec.key_discussion or '',
                'decisions': rec.decisions or '',
                'action_items': rec.action_items or '',
            }
            res = self.polish_mom_fields(
                payload,
                context_info={
                    'meeting_subject': rec.name or '',
                    'task_name': rec.task_id.name if rec.task_id else '',
                },
            )
            if not res.get('success'):
                raise UserError(res.get('error') or _('AI polish failed.'))
            rec.write(res['polished'])
        return True
