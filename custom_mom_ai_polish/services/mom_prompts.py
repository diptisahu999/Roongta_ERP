# -*- coding: utf-8 -*-
import json

ALLOWED_POLISH_FIELDS = ('key_discussion', 'decisions', 'action_items')

_FIELD_DESCRIPTIONS = {
    'key_discussion': 'Discussion Points / Notes (key topics, viewpoints, and context discussed)',
    'decisions': 'Decisions Taken (clear, unambiguous conclusions and approvals finalized)',
    'action_items': 'Action Items & Next Steps (clear action points, preserving owners and deadlines/targets)',
}


def _format_context_block(context_info, subject_label='Meeting Subject'):
    subject = (context_info or {}).get('meeting_subject') or ''
    task_name = (context_info or {}).get('task_name') or ''
    lines = []
    if subject:
        lines.append(f'{subject_label}: {subject}')
    if task_name:
        lines.append(f'Linked Task: {task_name}')
    return '\n'.join(lines) if lines else 'None provided'


def build_polish_prompts(clean_payload, context_info=None):
    """Construct strict prompts for light, professional MOM text polishing."""
    field_guide = '\n'.join(
        f'- "{k}": {_FIELD_DESCRIPTIONS[k]}' for k in clean_payload
    )
    context_block = _format_context_block(context_info, subject_label='Meeting Subject')

    system_prompt = (
        'You are an executive writing assistant embedded in an ERP Minutes of Meeting (MOM) tool, '
        'similar to Gmail/LinkedIn text polish.\n'
        'Make light, targeted improvements so the user\'s draft reads clearly, grammatically, '
        'and professionally while keeping their voice and structure intact.\n\n'
        'STRICT RULES:\n'
        '1. NEVER invent, assume, or add names, owners, deadlines, numbers, decisions, or facts '
        'that are not in the user\'s draft.\n'
        '2. Preserve all people names, task details, dates, amounts, and technical terms accurately.\n'
        '3. Keep edits minimal and natural — fix grammar, phrasing, and bullet clarity without '
        'unnecessary expansion.\n'
        '4. Keep each field aligned with its section purpose:\n'
        f'{field_guide}\n'
        '5. Return ONLY a valid JSON object containing the exact same keys present in the input JSON, '
        'with plain text values (use "\\n" and "• " bullets where appropriate; do NOT use Markdown '
        'bold/headers like ** or ##). No extra commentary or code fences.'
    )
    user_prompt = (
        f'Context:\n{context_block}\n\n'
        f'Lightly polish each field in this JSON object:\n'
        f'{json.dumps(clean_payload, ensure_ascii=False, indent=2)}'
    )
    return system_prompt, user_prompt


def build_smart_fill_prompts(raw_notes, available_users=None, context_info=None):
    """Construct prompts to logically structure and fill MOM title, attendees, discussion, decisions, and next steps."""
    users_list = [
        {'id': int(u['id']), 'name': str(u['name'])}
        for u in (available_users or [])
        if isinstance(u, dict) and u.get('id') and u.get('name')
    ]
    context_block = _format_context_block(context_info, subject_label='Existing Meeting Subject')
    users_block = json.dumps(users_list, ensure_ascii=False) if users_list else '[]'

    system_prompt = (
        'You are an intelligent ERP Minutes of Meeting (MOM) assistant.\n'
        'The user has provided rough typed notes or a raw Speech-to-Text (STT) voice transcript '
        'describing a meeting (which may contain spoken filler words, run-on sentences, or mixed topics).\n'
        'Your job is to logically separate, write professionally, and populate the MOM fields.\n\n'
        'STRICT RULES:\n'
        '1. NEVER invent facts, owners, deadlines, numbers, or decisions not present in the input.\n'
        '2. Fix any obvious speech-to-text grammar/punctuation issues and write in clear, professional business English.\n'
        '3. Populate a JSON object with ONLY these 5 exact keys:\n'
        '   - "name": A concise, professional Meeting Subject / Title (if Existing Meeting Subject is already '
        'provided and clear, return "" so we keep it; otherwise derive a short title from the notes).\n'
        '   - "key_discussion": Clear "• " bullet points of the topics, context, and points discussed ("" if none).\n'
        '   - "decisions": Clear "• " bullet points of conclusions, approvals, and decisions finalized ("" if none).\n'
        '   - "action_items": Clear "• " bullet points of action items and next steps, including owners and '
        'deadlines/targets when mentioned ("" if none).\n'
        '   - "attendee_ids": Array of integer user IDs from the Available Users list for people explicitly '
        'mentioned as attending/participating, allowing minor speech-to-text spelling variations (empty [] if none match).\n'
        '4. Use plain text with "\\n" and "• " bullets — do NOT use Markdown formatting like ** or ##.\n'
        '5. Return ONLY a valid JSON object with those 5 keys. No extra text or code fences.'
    )
    user_prompt = (
        f'Context:\n{context_block}\n\n'
        f'Available Users (for attendee_ids matching):\n{users_block}\n\n'
        f'Meeting Notes / Voice Transcript:\n{raw_notes.strip()}'
    )
    return system_prompt, user_prompt
