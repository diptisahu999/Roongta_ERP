# -*- coding: utf-8 -*-
{
    'name': 'MOM AI Polish',
    'version': '18.0.1.0.5',
    'category': 'Project',
    'summary': 'AI-powered writing polish for MOM Discussion, Decisions, and Action Items',
    'description': """
MOM AI Polish
=============
Adds an inline AI writing assistant (similar to LinkedIn / Gmail "Polish / Rewrite")
to the Minutes of Meeting (MOM) modal and form view:
- Polish Discussion Points, Decisions Taken, and Action Items individually or all at once
- Tone selector (Professional, Concise, Structured)
- One-click Undo per field to restore your original draft anytime
- Configurable AI provider (Anthropic / OpenAI-compatible) with automatic fallback to custom_ai_agent settings
    """,
    'author': 'Roongta ERP',
    'depends': [
        'base',
        'web',
        'custom_mom_task',
    ],
    'data': [
        'views/mom_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'custom_mom_ai_polish/static/src/css/mom_ai_quick_fill.css',
            'custom_mom_ai_polish/static/src/css/mom_ai_polish.css',
            'custom_mom_ai_polish/static/src/js/voice_stt.js',
            'custom_mom_ai_polish/static/src/js/sarvam_stt.js',
            'custom_mom_ai_polish/static/src/js/mom_ai_actions.js',
            'custom_mom_ai_polish/static/src/js/mom_ai_polish.js',
            'custom_mom_ai_polish/static/src/xml/mom_ai_quick_fill.xml',
            'custom_mom_ai_polish/static/src/xml/mom_ai_field_toolbar.xml',
            'custom_mom_ai_polish/static/src/xml/mom_ai_polish.xml',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
