# -*- coding: utf-8 -*-
"""
Project REST API Controller
============================
Exposes full CRUD operations for Projects and Tasks via public JSON endpoints.

Projects:
    GET    /api/projects                  - List all projects
    GET    /api/projects/<project_id>     - Get a single project by ID
    POST   /api/projects                  - Create a new project
    PUT    /api/projects/<project_id>     - Update a project
    DELETE /api/projects/<project_id>     - Delete a project by ID
    DELETE /api/projects?name=<name>      - Delete a project by exact name

Task Stages:
    GET    /api/task_stages               - List all task stages
    GET    /api/task_stages/<stage_id>    - Get a single stage by ID
    POST   /api/task_stages               - Create a new stage
    POST   /api/multiple_task_stages      - Bulk create multiple stages
    PUT    /api/task_stages/<stage_id>    - Update a stage
    PUT    /api/task_stages/move_task     - Move a task to a stage (by task & project name, brief response)
    DELETE /api/task_stages/<stage_id>    - Delete a stage

Tasks:
    GET    /api/tasks                     - List tasks for a project (requires project_id or project_name; optional ?status=...)
    GET    /api/tasks/status              - Brief task counts & list by project and status
    GET    /api/tasks/<task_id>           - Get a single task by ID
    POST   /api/tasks                     - Create a new task
    PUT    /api/tasks/<task_id>           - Update a task
    DELETE /api/tasks/<task_id>           - Delete a task by ID
    DELETE /api/tasks?task_name=...       - Delete a task by task_name + project_name (or task_id)

Analytics:
    GET    /api/analytics/tasks            - Numbers-only pending counts, plus optional department-wise, person-wise, and details
    GET    /api/analytics/pending_tasks    - Alias for /api/analytics/tasks
    GET    /api/analytics/user_performance - User on-time performance % and rating note (Admin/Manager: any user; User: self only)
"""

import calendar
from datetime import date, datetime, time, timedelta
import json
import logging
# pyrefly: ignore [missing-import]
from odoo import fields, http, SUPERUSER_ID
# pyrefly: ignore [missing-import]
from odoo.http import request, Response

_logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _json_response(data, status=200):
    """Return a JSON HTTP response with the correct Content-Type header."""
    return Response(
        json.dumps(data, default=str),
        status=status,
        mimetype='application/json',
    )


def _success(data):
    return _json_response({'status': 'success', 'data': data})


def _error(message, status=400, extra=None):
    _logger.warning("project_api error: %s", message)
    payload = {'status': 'error', 'message': message}
    if extra:
        payload.update(extra)
    return _json_response(payload, status=status)



def _authenticate_api():
    """
    Authenticates the API request using either an API token (Bearer header)
    or an active Odoo session. Returns the uid on success, or raises an Exception.
    """
    auth_header = request.httprequest.headers.get('Authorization')
    if auth_header and auth_header.startswith('Bearer '):
        token = auth_header.split(' ')[1]
        user = request.env['res.users'].sudo().search([('api_token', '=', token)], limit=1)
        if user:
            return user.id
        raise Exception("Invalid API Token")
    
    # Fallback to session
    if request.session.uid:
        return request.session.uid
        
    raise Exception("Unauthorized: Please provide an API Token or log in.")

def _parse_body():
    """Parse raw JSON request body. Returns dict or None on failure."""
    try:
        raw = request.httprequest.get_data(as_text=True)
        return json.loads(raw) if raw else {}
    except (json.JSONDecodeError, Exception) as e:
        _logger.error("Failed to parse request body: %s", e)
        return None


# ---------------------------------------------------------------------------
# Serializers
# ---------------------------------------------------------------------------

def _serialize_project(project):
    """Convert a project.project record to a plain dict."""
    # Task = project.env['project.task']
    # 
    # # Fetch all tasks explicitly (bypassing project.task_ids domain which excludes folded stages)
    # all_tasks = Task.search([('project_id', '=', project.id)])
    # 
    # done_count = 0
    # if 'state' in Task._fields:
    #     done_count = Task.search_count([('project_id', '=', project.id), ('state', 'in', ['1_done', '1_canceled', '03_approved'])])
    # elif 'is_closed' in Task._fields:
    #     done_count = Task.search_count([('project_id', '=', project.id), ('is_closed', '=', True)])
    # else:
    #     done_count = Task.search_count([('project_id', '=', project.id), ('stage_id.fold', '=', True)])
    #     
    # pending_count = len(all_tasks) - done_count

    return {
        'id': project.id,
        'name': project.name,
        # 'description': project.description or '',
        # 'user_id': {
        #     'id': project.user_id.id,
        #     'name': project.user_id.name,
        # } if project.user_id else None,
        # 'partner_id': {
        #     'id': project.partner_id.id,
        #     'name': project.partner_id.name,
        # } if project.partner_id else None,
        # 'date_start': project.date_start,
        # 'date': project.date,
        # 'task_count': project.task_count,
        # 'done_task_count': done_count,
        # 'pending_task_count': pending_count,
        # 'active': project.active,
        # 'create_date': project.create_date,
        # 'write_date': project.write_date,
        # 'assigned_user_ids': [
        #     {'id': u.id, 'name': u.name} for u in project.assigned_user_ids
        # ] if hasattr(project, 'assigned_user_ids') else [],
        # 'tag_ids': [
        #     {'id': t.id, 'name': t.name} for t in project.tag_ids
        # ] if hasattr(project, 'tag_ids') else [],
        # 'allocated_hours': project.allocated_hours if hasattr(project, 'allocated_hours') else 0.0,
        # 'stage_id': {
        #     'id': project.stage_id.id,
        #     'name': project.stage_id.name,
        # } if hasattr(project, 'stage_id') and project.stage_id else None,
        # 'department_id': {
        #     'id': project.department_id.id,
        #     'name': project.department_id.name,
        # } if hasattr(project, 'department_id') and project.department_id else None,
        # 'tasks': [
        #     _serialize_task(t) for t in all_tasks
        # ],
    }


def _serialize_task_stage(stage):
    """Convert a project.task.type record to a plain dict."""
    desc = ''
    if hasattr(stage, 'description'):
        desc = stage.description or ''
    elif hasattr(stage, 'note'):
        desc = stage.note or ''
        
    return {
        'id': stage.id,
        'name': stage.name,
        'sequence': stage.sequence,
        'description': desc,
        'fold': stage.fold if hasattr(stage, 'fold') else False,
        'project_ids': [
            {'id': p.id, 'name': p.name} for p in stage.project_ids
        ] if hasattr(stage, 'project_ids') else [],
    }

def _serialize_task(task):
    """Convert a project.task record to a plain dict."""
    tag_obj = None
    if hasattr(task, 'single_tag_id') and task.single_tag_id:
        tag_obj = {'id': task.single_tag_id.id, 'name': task.single_tag_id.name}
    elif task.tag_ids:
        tag_obj = {'id': task.tag_ids[0].id, 'name': task.tag_ids[0].name}

    return {
        'id': task.id,
        'name': task.name,
        'description': task.description or '',
        'project_id': {
            'id': task.project_id.id,
            'name': task.project_id.name,
        } if task.project_id else None,
        'user_ids': [
            {'id': u.id, 'name': u.name} for u in task.user_ids
        ],
        'stage_id': {
            'id': task.stage_id.id,
            'name': task.stage_id.name,
        } if task.stage_id else None,
        'priority': task.priority,
        'single_tag_id': tag_obj,
        'tag_name': tag_obj['name'] if tag_obj else None,
        'tag_ids': [
            {'id': t.id, 'name': t.name} for t in task.tag_ids
        ],
        'date_deadline': task.date_deadline,
        'date_assign': task.date_assign,
        'active': task.active,
        'create_date': task.create_date,
        'write_date': task.write_date,
        'department_id': {
            'id': task.department_id.id,
            'name': task.department_id.name,
        } if hasattr(task, 'department_id') and task.department_id else None,
    }

def _is_admin(user):
    """Check if the user is System Admin or Superuser (uid=1).
    NOTE: Do NOT call Odoo's built-in user._is_admin() here because the user
    record is typically browsed via .sudo(), and _is_admin() checks self.env.su
    which is always True in sudo context — making every user appear as admin.
    """
    if user.id == 1:  # SUPERUSER_ID
        return True
    group_admin = user.env.ref('base.group_system', raise_if_not_found=False)
    return bool(group_admin and group_admin in user.groups_id)

def _can_manage_tags(user):
    """Check if the user is System Admin, Project Admin, Custom Manager, or in Tag Creation group."""
    group_admin = user.env.ref('base.group_system', raise_if_not_found=False)
    group_pm = user.env.ref('project.group_project_manager', raise_if_not_found=False)
    group_cpm = user.env.ref('custom_project.group_project_manager_custom', raise_if_not_found=False)
    group_tag_create = user.env.ref('custom_project.group_project_tags_create', raise_if_not_found=False)

    return bool(
        (group_admin and group_admin in user.groups_id) or
        (group_pm and group_pm in user.groups_id) or
        (group_cpm and group_cpm in user.groups_id) or
        (group_tag_create and group_tag_create in user.groups_id)
    )

def _serialize_tag(tag):
    """Convert a project.tags record to a plain dict."""
    return {
        'id': tag.id,
        'name': tag.name,
        # 'color': tag.color if hasattr(tag, 'color') else 0,
    }

def _serialize_department(department):
    """Convert a hr.department record to a plain dict."""
    return {
        'id': department.id,
        'name': department.name,
        'manager_user_id': {
            'id': department.manager_user_id.id,
            'name': department.manager_user_id.name,
        } if hasattr(department, 'manager_user_id') and department.manager_user_id else None,
        'parent_id': {
            'id': department.parent_id.id,
            'name': department.parent_id.name,
        } if hasattr(department, 'parent_id') and department.parent_id else None,
        'company_id': {
            'id': department.company_id.id,
            'name': department.company_id.name,
        } if hasattr(department, 'company_id') and department.company_id else None,
    }

def _serialize_user_profile(user):
    """Convert a res.users record to a plain dict for profile."""
    group_admin = user.env.ref('base.group_system', raise_if_not_found=False)
    group_pm = user.env.ref('project.group_project_manager', raise_if_not_found=False)
    group_cpm = user.env.ref('custom_project.group_project_manager_custom', raise_if_not_found=False)
    
    return {
        'id': user.id,
        'name': user.name,
        # 'login': user.login,
        # 'email': user.email or '',
        'api_token': user.api_token,
        'department_id': {
            'id': user.department_id.id,
            'name': user.department_id.name,
        } if hasattr(user, 'department_id') and user.department_id else None,
        # 'company_id': {
        #     'id': user.company_id.id,
        #     'name': user.company_id.name,
        # }
        # if hasattr(user, 'company_id') and user.company_id else None,
        'is_admin': bool(group_admin and group_admin in user.groups_id),
        'is_project_manager': bool((group_pm and group_pm in user.groups_id) or (group_cpm and group_cpm in user.groups_id)),
        'can_manage_tags': _can_manage_tags(user),
    }


def _is_true_flag(val):
    """Interpret query/JSON boolean flags cleanly."""
    if isinstance(val, bool):
        return val
    return str(val or '').strip().lower() in ('1', 'true', 'yes', 'y')


def _is_admin_or_manager(user):
    """Check if user is System Admin, Project Admin, or Custom Project Manager."""
    if _is_admin(user):
        return True
    group_pm = user.env.ref('project.group_project_manager', raise_if_not_found=False)
    group_cpm = user.env.ref('custom_project.group_project_manager_custom', raise_if_not_found=False)
    return bool(
        (group_pm and group_pm in user.groups_id)
        or (group_cpm and group_cpm in user.groups_id)
    )


def _get_performance_assessment(perf_pct, total_done):
    """Return rating label and descriptive note based on on-time completion percentage."""
    if total_done <= 0:
        return 'No Data', "No completed tasks found yet to evaluate performance."
    if perf_pct >= 90.0:
        return 'Excellent', "Excellent performance (90% and above): consistently completes tasks on time."
    if perf_pct >= 80.0:
        return 'Good', "Good performance (80%–89.9%): reliably meets most task deadlines."
    if perf_pct >= 70.0:
        return 'Average', "Average performance (70%–79.9%): satisfactory, with room to improve on-time delivery."
    return 'Poor', "Poor performance (below 70%): too many tasks completed after the deadline; needs improvement."


def _resolve_user_by_id_or_name(raw_user_id=None, raw_user_name=''):
    """Resolve an active internal res.users record by ID or name, returning (user, error_response)."""
    Users = request.env['res.users'].sudo()
    if raw_user_id is not None and str(raw_user_id).strip() != '':
        try:
            uid_val = int(raw_user_id)
        except (TypeError, ValueError):
            return None, _error(f"Invalid user_id/employee_id '{raw_user_id}'. Must be an integer.", status=400)
        u_rec = Users.browse(uid_val)
        if not u_rec.exists():
            return None, _error(f"User with id={uid_val} not found.", status=404)
        return u_rec, None

    cleaned = str(raw_user_name or '').strip()
    if not cleaned:
        return None, _error("Please provide 'user_id' or 'user_name'.", status=400)

    matches = Users.search([('name', '=ilike', cleaned), ('share', '=', False), ('active', '=', True)])
    if not matches:
        matches = Users.search([('name', 'ilike', cleaned), ('share', '=', False), ('active', '=', True)])

    if not matches:
        return None, _error(f"User '{cleaned}' not found.", status=404)
    if len(matches) > 1:
        candidates = [{'user_id': u.id, 'name': u.name} for u in matches[:10]]
        return None, _error(
            f"Multiple users match '{cleaned}'. Please pass 'user_id' to select one.",
            status=409,
            extra={'candidates': candidates},
        )
    return matches, None


def _parse_iso_date(val):
    """Convert date, datetime, or YYYY-MM-DD string to a date object."""
    if not val:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    if isinstance(val, str):
        try:
            return datetime.strptime(val[:10], '%Y-%m-%d').date()
        except ValueError:
            return None
    return None


def _get_stage_maps():
    """Fetch stage metadata once per request for fast status classification."""
    Stage = request.env['project.task.type'].sudo()
    fields_to_read = ['id', 'name', 'fold']
    if 'is_closed' in Stage._fields:
        fields_to_read.append('is_closed')
    all_stages = Stage.search_read([], fields_to_read)
    name_map = {s['id']: (s.get('name') or '').strip() for s in all_stages}
    fold_map = {s['id']: bool(s.get('fold')) for s in all_stages}
    closed_map = {s['id']: bool(s.get('is_closed')) for s in all_stages}
    return name_map, fold_map, closed_map


def _classify_task_dict(task_dict, stage_name_map, stage_fold_map, stage_closed_map, today_date):
    """Classify a task dict into status flags matching custome_analytics & custom_dashboard."""
    st = task_dict.get('state') or ''
    stage_val = task_dict.get('stage_id')
    s_id = stage_val[0] if isinstance(stage_val, (list, tuple)) else stage_val
    st_name = stage_name_map.get(s_id, '').lower() if s_id else ''

    is_cancelled = (st == '1_canceled' or 'cancel' in st_name)

    done_stage_names = {
        'done', 'completed', 'task completed', 'task complete',
        'work done', 'pass', "md's approval done", 'complate', 'closed', 'finished',
    }
    is_done = False
    if not is_cancelled:
        if st == '1_done' or task_dict.get('is_closed') or (s_id and stage_closed_map.get(s_id)):
            is_done = True
        elif st_name in done_stage_names:
            is_done = True
        elif s_id and stage_fold_map.get(s_id) and not any(
            w in st_name for w in ('cancel', 'fail', 'hold', 'pending')
        ):
            is_done = True

    is_blocked = False
    if not is_done and not is_cancelled:
        if st in ('04_waiting_normal', '02_changes_requested', '05_management_discussion'):
            is_blocked = True
        elif any(w in st_name for w in ('hold', 'on hold', 'on_hold', 'blocked', 'block')):
            is_blocked = True

    not_started_names = {
        'to do', 'to-do', 'new', 'open', 'activities still not started', 'task assigned',
    }
    is_not_started = (
        not is_done
        and not is_cancelled
        and not is_blocked
        and st_name in not_started_names
        and str(task_dict.get('task_progress', '0') or '0') == '0'
    )
    is_in_progress = not is_done and not is_cancelled and not is_blocked and not is_not_started
    is_pending = not is_done and not is_cancelled

    dd_date = _parse_iso_date(task_dict.get('date_deadline'))
    is_overdue = bool(is_pending and dd_date and dd_date < today_date)
    is_due_today = bool(is_pending and dd_date and dd_date == today_date)

    return {
        'is_pending': is_pending,
        'is_done': is_done,
        'is_cancelled': is_cancelled,
        'is_blocked': is_blocked,
        'is_not_started': is_not_started,
        'is_in_progress': is_in_progress,
        'is_overdue': is_overdue,
        'is_due_today': is_due_today,
    }


_STATUS_ALIASES = {
    '': 'all',
    'all': 'all',
    'pending': 'pending',
    'open': 'pending',
    'incomplete': 'pending',
    'not_started': 'not_started',
    'todo': 'not_started',
    'to_do': 'not_started',
    'in_progress': 'in_progress',
    'progress': 'in_progress',
    'blocked': 'blocked',
    'hold': 'blocked',
    'on_hold': 'blocked',
    'overdue': 'overdue',
    'due_today': 'due_today',
    'completed': 'completed',
    'done': 'completed',
    'cancelled': 'cancelled',
    'canceled': 'cancelled',
}


def _normalize_status_filter(raw_status):
    """Normalize a status query parameter; returns (canonical_key, error_response)."""
    key = str(raw_status or '').strip().lower().replace('-', '_').replace(' ', '_')
    if key in _STATUS_ALIASES:
        return _STATUS_ALIASES[key], None
    valid = 'all, pending, not_started, in_progress, blocked, overdue, due_today, completed, cancelled'
    return None, _error(f"Invalid status '{raw_status}'. Valid values: {valid}.", status=400)


def _matches_status(status_key, flags):
    """Return True if task status flags match the requested canonical status."""
    mapping = {
        'all': True,
        'pending': flags['is_pending'],
        'not_started': flags['is_not_started'],
        'in_progress': flags['is_in_progress'],
        'blocked': flags['is_blocked'],
        'overdue': flags['is_overdue'],
        'due_today': flags['is_due_today'],
        'completed': flags['is_done'],
        'cancelled': flags['is_cancelled'],
    }
    return mapping.get(status_key, True)


def _resolve_project_by_id_or_name(uid, project_id=None, project_name=''):
    """Resolve a project.project record by ID or name, returning (project, error_response)."""
    Project = request.env['project.project'].with_user(uid)
    if project_id is not None and str(project_id).strip() != '':
        try:
            pid = int(project_id)
        except (TypeError, ValueError):
            return None, _error(f"Invalid project_id '{project_id}'. Must be an integer.", status=400)
        project = Project.browse(pid)
        if not project.exists():
            return None, _error(f"Project with id={pid} not found.", status=404)
        return project, None

    cleaned_name = str(project_name or '').strip()
    if not cleaned_name:
        return None, _error(
            "Please provide the project ('project_id' or 'project_name').",
            status=400,
        )

    matches = Project.search([('name', '=ilike', cleaned_name), ('active', '=', True)])
    if not matches:
        matches = Project.search([('name', 'ilike', cleaned_name), ('active', '=', True)])

    if not matches:
        return None, _error(f"Project '{cleaned_name}' not found.", status=404)
    if len(matches) > 1:
        candidates = [{'id': p.id, 'name': p.name} for p in matches[:10]]
        return None, _error(
            f"Multiple projects match '{cleaned_name}'. Please pass 'project_id' to select one.",
            status=409,
            extra={'candidates': candidates},
        )
    return matches, None


def _serialize_task_brief(task):
    """Return a concise task representation suitable for voice/AI and summary lists."""
    return {
        'id': task.id,
        'name': task.name,
        'project': task.project_id.name if task.project_id else None,
        'stage': task.stage_id.name if task.stage_id else None,
        'state': task.state if hasattr(task, 'state') else None,
        'priority': task.priority,
        'date_deadline': task.date_deadline,
        'assignees': [u.name for u in task.user_ids],
    }


def _compute_date_bounds(date_range, date_from, date_to, today_date):
    """Resolve (start_date, end_date, error_response) for analytics date filtering."""
    if date_from and date_to:
        start_d = _parse_iso_date(date_from)
        end_d = _parse_iso_date(date_to)
        if not start_d or not end_d:
            return None, None, _error("Invalid date_from/date_to format. Use YYYY-MM-DD.", status=400)
        return start_d, end_d, None

    rng = str(date_range or 'all').strip().lower()
    if rng == 'today':
        return today_date, today_date, None
    if rng == '7d':
        return today_date - timedelta(days=7), today_date, None
    if rng == '30d':
        return today_date - timedelta(days=30), today_date, None
    if rng == '90d':
        return today_date - timedelta(days=90), today_date, None
    if rng == 'this_month':
        start_d = today_date.replace(day=1)
        _, last_day = calendar.monthrange(today_date.year, today_date.month)
        return start_d, today_date.replace(day=last_day), None
    if rng == 'last_month':
        first_this = today_date.replace(day=1)
        end_d = first_this - timedelta(days=1)
        return end_d.replace(day=1), end_d, None
    if rng == 'this_year':
        return today_date.replace(month=1, day=1), today_date.replace(month=12, day=31), None
    return None, None, None


def _accumulate_bucket(bucket, flags):
    """Increment shared breakdown counters for a classified task."""
    bucket['total_tasks'] += 1
    if flags['is_pending']:
        bucket['pending_tasks'] += 1
    if flags['is_in_progress']:
        bucket['in_progress_tasks'] += 1
    if flags['is_not_started']:
        bucket['not_started_tasks'] += 1
    if flags['is_blocked']:
        bucket['blocked_tasks'] += 1
    if flags['is_overdue']:
        bucket['overdue_tasks'] += 1
    if flags['is_done']:
        bucket['completed_tasks'] += 1


def _finalize_breakdown(stats_iter):
    """Sort breakdown entries by pending count and compute completion_rate."""
    entries = sorted(stats_iter, key=lambda item: (item['pending_tasks'], item['total_tasks']), reverse=True)
    for item in entries:
        item['completion_rate'] = (
            round((item['completed_tasks'] / item['total_tasks']) * 100, 1)
            if item['total_tasks'] > 0 else 0.0
        )
    return entries


# ---------------------------------------------------------------------------
# Controller
# ---------------------------------------------------------------------------

class ProjectApiController(http.Controller):

    # -----------------------------------------------------------------------
    # AUTHENTICATION endpoint
    # -----------------------------------------------------------------------

    @http.route('/api/login', type='http', auth='public', methods=['POST'], csrf=False, cors='*')
    def api_login(self, **kwargs):
        try:
            body = _parse_body()
            db = body.get('db')
            login = body.get('login')
            password = body.get('password')
            
            if not db or not login or not password:
                return _error("db, login, and password are required fields")
                
            credential = {'login': login, 'password': password, 'type': 'password'}
            auth_info = request.session.authenticate(db, credential)
            uid = auth_info.get('uid') if isinstance(auth_info, dict) else auth_info
            
            if not uid:
                return _error("Invalid credentials", status=401)
                
            user = request.env['res.users'].sudo().browse(uid)
            if not user.api_token:
                user.generate_api_token()
                
            return _success({
                'uid': uid,
                'name': user.name,
                'api_token': user.api_token,
                'session_id': request.session.sid,
            })
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # PROFILE endpoints
    # -----------------------------------------------------------------------

    @http.route('/api/profile', type='http', auth='public', methods=['GET'], csrf=False)
    def get_profile(self, **kwargs):
        """
        GET /api/profile
        Returns the profile of the currently authenticated user.
        """
        try:
            uid = _authenticate_api()
            user = request.env['res.users'].sudo().browse(uid)
            if not user.exists():
                return _error("User profile not found.", status=404)
                
            if not user.api_token:
                user.generate_api_token()
                
            return _success(_serialize_user_profile(user))
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # PROJECT endpoints
    # -----------------------------------------------------------------------

    @http.route('/api/projects', type='http', auth='public', methods=['GET'], csrf=False)
    def get_projects(self, **kwargs):
        """
        GET /api/projects
        Optional query params:
            ?name=<str>       - filter by project name (ilike)
            ?limit=<int>      - max records (default 100)
            ?offset=<int>     - pagination offset (default 0)
        """
        try:
            uid = _authenticate_api()
            domain = [('active', '=', True)]

            name_filter = kwargs.get('name')
            if name_filter:
                domain.append(('name', 'ilike', name_filter))

            limit = int(kwargs.get('limit', 100))
            offset = int(kwargs.get('offset', 0))

            projects = request.env['project.project'].with_user(uid).search(
                domain, limit=limit, offset=offset, order='id asc'
            )
            total = request.env['project.project'].with_user(uid).search_count(domain)

            return _success({
                'total': total,
                'limit': limit,
                'offset': offset,
                'projects': [_serialize_project(p) for p in projects],
            })
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/projects/<int:project_id>', type='http', auth='public', methods=['GET'], csrf=False)
    def get_project(self, project_id, **kwargs):
        """
        GET /api/projects/<project_id>
        Returns a single project by ID.
        """
        try:
            uid = _authenticate_api()
            project = request.env['project.project'].with_user(uid).browse(project_id)
            if not project.exists():
                return _error(f"Project with id={project_id} not found.", status=404)
            return _success(_serialize_project(project))
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/projects', type='http', auth='public', methods=['POST'], csrf=False)
    def create_project(self, **kwargs):
        """
        POST /api/projects
        Body (JSON):
            {
                "name": "Project Name",                          (required)
                "description": "...",                            (optional)
                "user_id": <int>,                                (optional, project manager user ID)
                "partner_id": <int>,                             (optional, customer partner ID)
                "date_start": "YYYY-MM-DD",                      (optional)
                "date": "YYYY-MM-DD",                            (optional, deadline)
                "department_id": <int>,                          (optional)
                "department_name": "str",                        (optional)
                "assigned_user_ids": [<int>, <int>, ...],        (optional, list of user IDs to assign - supports multiple)
                "assigned_user_names": ["Name1", "Name2", ...],  (optional, list of user names to assign - supports multiple)
                "tag_name": "Urgent",                            (optional, single tag string)
                "tag_id": <int>                                  (optional, single tag ID)
            }

        Examples for assigning multiple users:
            {"assigned_user_names": ["John Doe", "Jane Smith", "Bob Wilson"]}
            {"assigned_user_ids": [5, 12, 23]}
            {"assigned_user_names": "John Doe, Jane Smith, Bob Wilson"}  (comma-separated string also works)
        """
        try:
            uid = _authenticate_api()
            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")

            name = body.get('name', '').strip()
            if not name:
                return _error("'name' field is required.")

            vals = {'name': name}

            if 'description' in body:
                vals['description'] = body['description']

            # Validate user_id (project manager) exists
            if 'user_id' in body and body['user_id']:
                user_id = int(body['user_id'])
                user = request.env['res.users'].with_user(uid).browse(user_id)
                if not user.exists():
                    return _error(f"User with id={user_id} not found. Use GET /api/users to see valid IDs.", status=404)
                vals['user_id'] = user_id

            # Validate partner_id (customer) exists and auto-detect its company
            if 'partner_id' in body and body['partner_id']:
                partner_id = int(body['partner_id'])
                partner = request.env['res.partner'].with_user(uid).browse(partner_id)
                if not partner.exists():
                    return _error(f"Partner with id={partner_id} not found. Use GET /api/partners to see valid IDs.", status=404)
                vals['partner_id'] = partner_id

                # Auto-set company_id to match the partner's company (avoids multi-company FK conflict)
                if 'company_id' not in body:
                    if partner.company_id:
                        vals['company_id'] = partner.company_id.id
                    elif partner.commercial_partner_id and partner.commercial_partner_id.company_id:
                        vals['company_id'] = partner.commercial_partner_id.company_id.id

            # Allow explicit company_id override
            if 'company_id' in body and body['company_id']:
                vals['company_id'] = int(body['company_id'])

            if 'date_start' in body:
                vals['date_start'] = body['date_start']
            if 'date' in body:
                vals['date'] = body['date']

            if 'department_id' in body and body['department_id']:
                vals['department_id'] = int(body['department_id'])
            elif 'department_name' in body and body['department_name']:
                dept_name = str(body['department_name']).strip()
                dept = request.env['hr.department'].with_user(uid).search([('name', '=ilike', dept_name)], limit=1)
                if not dept:
                    return _error(f"Department '{dept_name}' not found.", status=404)
                vals['department_id'] = dept.id

            # Default department based on authenticated user (for managers and regular users, not admin)
            if 'department_id' not in vals:
                auth_user = request.env['res.users'].sudo().browse(uid)
                if not _is_admin(auth_user) and hasattr(auth_user, 'department_id') and auth_user.department_id:
                    vals['department_id'] = auth_user.department_id.id

            if 'assigned_user_ids' in body and isinstance(body['assigned_user_ids'], list):
                assigned_user_ids = [int(u_id) for u_id in body['assigned_user_ids']]
                existing_users = request.env['res.users'].with_user(uid).search([('id', 'in', assigned_user_ids)])
                if len(existing_users) != len(assigned_user_ids):
                    missing_ids = set(assigned_user_ids) - set(existing_users.ids)
                    return _error(f"Users with ids {list(missing_ids)} not found.", status=404)
                vals['assigned_user_ids'] = [(6, 0, assigned_user_ids)]
            elif 'assigned_user_names' in body and body['assigned_user_names']:
                names_input = body['assigned_user_names']
                if isinstance(names_input, str):
                    names_list = [n.strip() for n in names_input.split(',') if n.strip()]
                elif isinstance(names_input, list):
                    names_list = [str(n).strip() for n in names_input if str(n).strip()]
                else:
                    names_list = []
                
                if names_list:
                    assigned_user_ids = []
                    missing_names = []
                    for user_name in names_list:
                        user = request.env['res.users'].with_user(uid).search([('name', '=ilike', user_name)], limit=1)
                        if user:
                            assigned_user_ids.append(user.id)
                        else:
                            missing_names.append(user_name)
                    if missing_names:
                        return _error(f"Users with names {missing_names} not found.", status=404)
                    vals['assigned_user_ids'] = [(6, 0, assigned_user_ids)]

            # Optional Tag (tag_name or tag_id)
            tag_name_val = body.get('tag_name') or body.get('tag') or body.get('tag_names') or body.get('tags')
            tag_id_val = body.get('tag_id') or body.get('tag_ids') or body.get('single_tag_id')

            selected_tag_id = None

            if tag_name_val:
                if isinstance(tag_name_val, list):
                    tag_name_str = str(tag_name_val[0]).strip() if tag_name_val else ''
                else:
                    tag_name_str = str(tag_name_val).strip()

                if tag_name_str:
                    tag = request.env['project.tags'].with_user(uid).search([('name', '=ilike', tag_name_str)], limit=1)
                    if not tag:
                        user_rec = request.env['res.users'].sudo().browse(uid)
                        if not _can_manage_tags(user_rec):
                            return _error(f"Tag '{tag_name_str}' does not exist. Only Administrators and assigned Managers can create new tags.", status=403)
                        tag = request.env['project.tags'].sudo().create({'name': tag_name_str})
                    selected_tag_id = tag.id
            elif tag_id_val:
                if isinstance(tag_id_val, list):
                    selected_tag_id = int(tag_id_val[0]) if tag_id_val else None
                elif str(tag_id_val).isdigit():
                    selected_tag_id = int(tag_id_val)

            if selected_tag_id:
                vals['tag_ids'] = [(6, 0, [selected_tag_id])]

            # Use all companies in context so cross-company partner links never block creation
            all_company_ids = request.env['res.company'].with_user(uid).search([]).ids
            project = (
                request.env['project.project']
                .with_user(uid)
                .with_context(allowed_company_ids=all_company_ids)
                .create(vals)
            )
            _logger.info("project_api: Created project id=%s name=%s company_id=%s",
                         project.id, project.name, project.company_id.id)
            return _success(_serialize_project(project))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route(['/api/projects/<int:project_id>', '/api/projects'], type='http', auth='public', methods=['PUT'], csrf=False)
    def update_project(self, project_id=None, **kwargs):
        """
        PUT /api/projects/<project_id> or PUT /api/projects
        Body (JSON): any subset of project fields to update.
            {
                "project_id": <int>,                             (required if not in URL)
                "name": "New Name",
                "description": "...",
                "user_id": <int>,
                "partner_id": <int>,
                "date_start": "YYYY-MM-DD",
                "date": "YYYY-MM-DD",
                "department_id": <int>,
                "department_name": "str",
                "assigned_user_ids": [<int>, <int>, ...],        (optional, list of user IDs - supports multiple)
                "assigned_user_names": ["Name1", "Name2", ...],  (optional, list of user names - supports multiple)
                "tag_name": "Urgent",
                "tag_id": <int>
            }

        Examples for assigning multiple users:
            {"assigned_user_names": ["John Doe", "Jane Smith", "Bob Wilson"]}
            {"assigned_user_ids": [5, 12, 23]}
            {"assigned_user_names": "John Doe, Jane Smith, Bob Wilson"}  (comma-separated string also works)
        """
        try:
            uid = _authenticate_api()
            
            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")
                
            if project_id is None:
                project_id = body.get('project_id')
                if not project_id:
                    return _error("project_id is required either in URL or JSON body.", status=400)
            
            project = request.env['project.project'].with_user(uid).browse(int(project_id))
            if not project.exists():
                return _error(f"Project with id={project_id} not found.", status=404)

            if not body:
                return _error("No fields provided to update.")

            vals = {}
            allowed_fields = ['name', 'description', 'user_id', 'partner_id', 'date_start', 'date', 'active', 'department_id']
            for field in allowed_fields:
                if field in body:
                    vals[field] = body[field]

            if 'department_name' in body:
                dept_name = body['department_name'].strip()
                dept = request.env['hr.department'].with_user(uid).search([('name', '=ilike', dept_name)], limit=1)
                if not dept:
                    return _error(f"Department '{dept_name}' not found.", status=404)
                vals['department_id'] = dept.id

            if 'assigned_user_ids' in body and isinstance(body['assigned_user_ids'], list):
                assigned_user_ids = [int(u_id) for u_id in body['assigned_user_ids']]
                existing_users = request.env['res.users'].with_user(uid).search([('id', 'in', assigned_user_ids)])
                if len(existing_users) != len(assigned_user_ids):
                    missing_ids = set(assigned_user_ids) - set(existing_users.ids)
                    return _error(f"Users with ids {list(missing_ids)} not found.", status=404)
                vals['assigned_user_ids'] = [(6, 0, assigned_user_ids)]
            elif 'assigned_user_names' in body:
                names_input = body['assigned_user_names']
                if isinstance(names_input, str):
                    names_list = [n.strip() for n in names_input.split(',')]
                elif isinstance(names_input, list):
                    names_list = names_input
                else:
                    names_list = []
                
                if names_list:
                    assigned_user_ids = []
                    missing_names = []
                    for user_name in names_list:
                        if not user_name:
                            continue
                        user = request.env['res.users'].with_user(uid).search([('name', '=ilike', user_name.strip())], limit=1)
                        if user:
                            assigned_user_ids.append(user.id)
                        else:
                            missing_names.append(user_name)
                    if missing_names:
                        return _error(f"Users with names {missing_names} not found.", status=404)
                    vals['assigned_user_ids'] = [(6, 0, assigned_user_ids)]

            # Handle single tag update
            tag_name_val = body.get('tag_name') or body.get('tag') or body.get('tag_names') or body.get('tags')
            tag_id_val = body.get('tag_id') or body.get('tag_ids') or body.get('single_tag_id')

            if tag_name_val:
                if isinstance(tag_name_val, list):
                    if len(tag_name_val) > 1:
                        return _error("Only one tag can be assigned to a project.")
                    tag_name_str = str(tag_name_val[0]).strip() if tag_name_val else ''
                else:
                    tag_name_str = str(tag_name_val).strip()

                if tag_name_str:
                    tag = request.env['project.tags'].with_user(uid).search([('name', '=ilike', tag_name_str)], limit=1)
                    if not tag:
                        user_rec = request.env['res.users'].sudo().browse(uid)
                        if not _can_manage_tags(user_rec):
                            return _error(f"Tag '{tag_name_str}' does not exist. Only Administrators and assigned Managers can create new tags.", status=403)
                        tag = request.env['project.tags'].sudo().create({'name': tag_name_str})
                    vals['tag_ids'] = [(6, 0, [tag.id])]
            elif tag_id_val:
                if isinstance(tag_id_val, list):
                    if len(tag_id_val) > 1:
                        return _error("Only one tag can be assigned to a project.")
                    tid = int(tag_id_val[0]) if tag_id_val else None
                elif str(tag_id_val).isdigit():
                    tid = int(tag_id_val)
                else:
                    tid = None
                if tid:
                    vals['tag_ids'] = [(6, 0, [tid])]

            if not vals:
                return _error(f"No valid fields to update. Allowed: {allowed_fields} + ['assigned_user_ids', 'assigned_user_names', 'department_name', 'tag_name', 'tag_id']")

            project.write(vals)
            _logger.info("project_api: Updated project id=%s", project_id)
            return _success(_serialize_project(project))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/projects/<int:project_id>', type='http', auth='public', methods=['DELETE'], csrf=False)
    def delete_project(self, project_id, **kwargs):
        """
        DELETE /api/projects/<project_id>
        Permanently deletes the project and its related updates.
        """
        try:
            uid = _authenticate_api()
            project = request.env['project.project'].with_user(uid).browse(project_id)
            if not project.exists():
                return _error(f"Project with id={project_id} not found.", status=404)

            body = _parse_body() or {}
            dept_name = body.get('department_name') or kwargs.get('department_name')
            if not dept_name:
                return _error("Field 'department_name' is required in the request body or query parameters.", status=400)
                
            dept_name = dept_name.strip()
            dept = request.env['hr.department'].with_user(uid).search([('name', '=ilike', dept_name)], limit=1)
            if not dept:
                return _error(f"Department '{dept_name}' not found.", status=404)
            if project.department_id.id != dept.id:
                return _error(f"Project does not belong to department '{dept_name}'.", status=403)

            project_name = project.name
            
            # Prevent Odoo UserError: "These tasks have some timesheet entries referencing them."
            if 'task_id' in request.env['account.analytic.line']._fields:
                timesheets = request.env['account.analytic.line'].with_user(uid).search([
                    '|', ('project_id', '=', project.id), ('task_id', 'in', project.task_ids.ids)
                ])
                if timesheets:
                    timesheets.unlink()

            # Prevent PostgreSQL foreign key constraint violation:
            # "update or delete on table account_analytic_account violates foreign key constraint"
            for field_name in ['analytic_account_id', 'account_id']:
                account = getattr(project, field_name, False)
                if account:
                    lines = request.env['account.analytic.line'].with_user(uid).search([
                        ('account_id', '=', account.id)
                    ])
                    if lines:
                        lines.unlink()

            project.unlink()
            _logger.info("project_api: Deleted project id=%s name=%s", project_id, project_name)
            return _success({'deleted': True, 'id': project_id, 'name': project_name})

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/projects', type='http', auth='public', methods=['DELETE'], csrf=False)
    def delete_project_by_name(self, **kwargs):
        """
        DELETE /api/projects?name=<project_name>
        Deletes a project identified by its exact name.

        Query params:
            name  (required) - exact project name to delete
            force (optional) - set to '1' to delete even when multiple projects
                               share the same name (deletes ALL matches)

        Examples:
            DELETE /api/projects?name=CinemaProject
            DELETE /api/projects?name=CinemaProject&force=1
        """
        try:
            uid = _authenticate_api()
            name = kwargs.get('name') or kwargs.get('Project') or kwargs.get('project_name') or ''
            name = name.strip()
            if not name:
                return _error("Query parameter 'name' or 'Project' is required.", status=400)

            force = kwargs.get('force', '0') == '1'

            domain = [('name', '=', name)]

            body = _parse_body() or {}
            dept_name = body.get('department_name') or kwargs.get('department_name')
            if not dept_name:
                return _error("Field 'department_name' is required in the request body or query parameters.", status=400)
                
            dept_name = dept_name.strip()
            dept = request.env['hr.department'].with_user(uid).search([('name', '=ilike', dept_name)], limit=1)
            if not dept:
                return _error(f"Department '{dept_name}' not found.", status=404)
            domain.append(('department_id', '=', dept.id))

            # Search for projects matching the exact name (and department if provided)
            projects = request.env['project.project'].with_user(uid).search(domain)

            if not projects:
                return _error(f"No project found with name='{name}'.", status=404)

            if len(projects) > 1 and not force:
                return _error(
                    f"Found {len(projects)} projects named '{name}'. "
                    "Add '&force=1' to delete all of them, or use DELETE /api/projects/<id> to target one by ID.",
                    status=409,
                )

            deleted_ids = []
            for project in projects:
                project_id = project.id
                project_name = project.name

                # Remove timesheets linked to the project or its tasks
                if 'task_id' in request.env['account.analytic.line']._fields:
                    timesheets = request.env['account.analytic.line'].with_user(uid).search([
                        '|', ('project_id', '=', project_id), ('task_id', 'in', project.task_ids.ids)
                    ])
                    if timesheets:
                        timesheets.unlink()

                # Remove analytic lines tied to the project's analytic account
                for field_name in ['analytic_account_id', 'account_id']:
                    account = getattr(project, field_name, False)
                    if account:
                        lines = request.env['account.analytic.line'].with_user(uid).search([
                            ('account_id', '=', account.id)
                        ])
                        if lines:
                            lines.unlink()

                project.unlink()
                _logger.info("project_api: Deleted project id=%s name=%s (by name)", project_id, project_name)
                deleted_ids.append(project_id)

            return _success({
                'deleted': True,
                'name': name,
                'deleted_ids': deleted_ids,
                'count': len(deleted_ids),
            })

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # TASK STAGE endpoints
    # -----------------------------------------------------------------------

    @http.route('/api/task_stages', type='http', auth='public', methods=['GET'], csrf=False)
    def get_task_stages(self, **kwargs):
        """
        GET /api/task_stages
        Optional query params:
            ?name=<str>    - filter by stage name (ilike)
            ?limit=<int>   - max records (default 100)
            ?offset=<int>  - pagination offset (default 0)
        """
        try:
            uid = _authenticate_api()
            domain = []

            name_filter = kwargs.get('name')
            if name_filter:
                domain.append(('name', 'ilike', name_filter))

            limit = int(kwargs.get('limit', 100))
            offset = int(kwargs.get('offset', 0))

            stages = request.env['project.task.type'].with_user(uid).search(
                domain, limit=limit, offset=offset, order='sequence asc, id asc'
            )
            total = request.env['project.task.type'].with_user(uid).search_count(domain)

            return _success({
                'total': total,
                'limit': limit,
                'offset': offset,
                'task_stages': [_serialize_task_stage(s) for s in stages],
            })
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/task_stages/<int:stage_id>', type='http', auth='public', methods=['GET'], csrf=False)
    def get_task_stage(self, stage_id, **kwargs):
        """
        GET /api/task_stages/<stage_id>
        Returns a single task stage by ID.
        """
        try:
            uid = _authenticate_api()
            stage = request.env['project.task.type'].with_user(uid).browse(stage_id)
            if not stage.exists():
                return _error(f"Task stage with id={stage_id} not found.", status=404)
            return _success(_serialize_task_stage(stage))
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/task_stages', type='http', auth='public', methods=['POST'], csrf=False)
    def create_task_stage(self, **kwargs):
        """
        POST /api/task_stages
        Body (JSON):
            {
                "name": "Stage Name",            (required)
                "sequence": <int>,               (optional)
                "description": "...",            (optional)
                "fold": true/false,              (optional)
                "project_ids": [<int>, ...],     (optional)
                "project_name": "Project Name",  (optional)
                "project_names": ["Proj 1", ...] (optional)
            }
        """
        try:
            uid = _authenticate_api()
            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")

            name = body.get('name', '').strip()
            if not name:
                return _error("'name' field is required.")

            vals = {'name': name}

            if 'sequence' in body:
                vals['sequence'] = int(body['sequence'])
            if 'description' in body and 'description' in request.env['project.task.type']._fields:
                vals['description'] = body['description']
            elif 'description' in body and 'note' in request.env['project.task.type']._fields:
                vals['note'] = body['description']
            if 'fold' in body:
                vals['fold'] = bool(body['fold'])
                
            project_ids_list = []
            if 'project_ids' in body and isinstance(body['project_ids'], list):
                project_ids_list.extend([int(pid) for pid in body['project_ids']])
                
            if 'project_name' in body:
                proj_name = body['project_name'].strip()
                project = request.env['project.project'].sudo().search([('name', 'ilike', proj_name)], limit=1)
                if not project:
                    return _error(f"Project '{proj_name}' not found.", status=404)
                if project.id not in project_ids_list:
                    project_ids_list.append(project.id)

            if 'project_names' in body and isinstance(body['project_names'], list):
                for p_name in body['project_names']:
                    project = request.env['project.project'].sudo().search([('name', 'ilike', p_name.strip())], limit=1)
                    if not project:
                        return _error(f"Project '{p_name}' not found.", status=404)
                    if project.id not in project_ids_list:
                        project_ids_list.append(project.id)

            if project_ids_list:
                vals['project_ids'] = [(6, 0, project_ids_list)]

            stage = request.env['project.task.type'].with_user(uid).create(vals)
            _logger.info("project_api: Created task stage id=%s name=%s", stage.id, stage.name)
            return _success(_serialize_task_stage(stage))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/multiple_task_stages', type='http', auth='public', methods=['POST'], csrf=False)
    def create_multiple_task_stages(self, **kwargs):
        """
        POST /api/multiple_task_stages
        Body (JSON):
            {
                "name": "Stage1,Stage2,Stage3",  (required)
                "sequence": <int>,               (optional)
                "description": "...",            (optional)
                "fold": true/false,              (optional)
                "project_ids": [<int>, ...],     (optional)
                "project_name": "Project Name",  (optional)
                "project_names": ["Proj 1", ...] (optional)
            }
        """
        try:
            uid = _authenticate_api()
            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")

            name = body.get('name', '').strip()
            if not name:
                return _error("'name' field is required.")

            names = [n.strip() for n in name.split(',') if n.strip()]
            if not names:
                return _error("No valid stage names provided.")

            base_vals = {}
            if 'sequence' in body:
                base_vals['sequence'] = int(body['sequence'])
            if 'description' in body and 'description' in request.env['project.task.type']._fields:
                base_vals['description'] = body['description']
            elif 'description' in body and 'note' in request.env['project.task.type']._fields:
                base_vals['note'] = body['description']
            if 'fold' in body:
                base_vals['fold'] = bool(body['fold'])
                
            project_ids_list = []
            if 'project_ids' in body and isinstance(body['project_ids'], list):
                project_ids_list.extend([int(pid) for pid in body['project_ids']])
                
            if 'project_name' in body:
                proj_name = body['project_name'].strip()
                project = request.env['project.project'].sudo().search([('name', 'ilike', proj_name)], limit=1)
                if not project:
                    return _error(f"Project '{proj_name}' not found.", status=404)
                if project.id not in project_ids_list:
                    project_ids_list.append(project.id)

            if 'project_names' in body and isinstance(body['project_names'], list):
                for p_name in body['project_names']:
                    project = request.env['project.project'].sudo().search([('name', 'ilike', p_name.strip())], limit=1)
                    if not project:
                        return _error(f"Project '{p_name}' not found.", status=404)
                    if project.id not in project_ids_list:
                        project_ids_list.append(project.id)

            if project_ids_list:
                base_vals['project_ids'] = [(6, 0, project_ids_list)]

            vals_list = []
            for n in names:
                v = dict(base_vals)
                v['name'] = n
                vals_list.append(v)

            stages = request.env['project.task.type'].with_user(uid).create(vals_list)
            _logger.info("project_api: Bulk created task stages %s", stages.ids)
            
            return _success([_serialize_task_stage(s) for s in stages])

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/task_stages/<int:stage_id>', type='http', auth='public', methods=['PUT'], csrf=False)
    def update_task_stage(self, stage_id, **kwargs):
        """
        PUT /api/task_stages/<stage_id>
        """
        try:
            uid = _authenticate_api()
            stage = request.env['project.task.type'].with_user(uid).browse(stage_id)
            if not stage.exists():
                return _error(f"Task stage with id={stage_id} not found.", status=404)

            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")
            if not body:
                return _error("No fields provided to update.")

            vals = {}
            simple_fields = ['name', 'sequence', 'fold']
            for field in simple_fields:
                if field in body:
                    vals[field] = body[field]
                    
            if 'description' in body:
                if 'description' in request.env['project.task.type']._fields:
                    vals['description'] = body['description']
                elif 'note' in request.env['project.task.type']._fields:
                    vals['note'] = body['description']

            project_ids_list = []
            has_project_update = False
            
            if 'project_ids' in body and isinstance(body['project_ids'], list):
                project_ids_list.extend([int(pid) for pid in body['project_ids']])
                has_project_update = True
                
            if 'project_name' in body:
                proj_name = body['project_name'].strip()
                project = request.env['project.project'].sudo().search([('name', 'ilike', proj_name)], limit=1)
                if not project:
                    return _error(f"Project '{proj_name}' not found.", status=404)
                if project.id not in project_ids_list:
                    project_ids_list.append(project.id)
                has_project_update = True

            if 'project_names' in body and isinstance(body['project_names'], list):
                for p_name in body['project_names']:
                    project = request.env['project.project'].sudo().search([('name', 'ilike', p_name.strip())], limit=1)
                    if not project:
                        return _error(f"Project '{p_name}' not found.", status=404)
                    if project.id not in project_ids_list:
                        project_ids_list.append(project.id)
                has_project_update = True

            if has_project_update:
                vals['project_ids'] = [(6, 0, project_ids_list)]

            if not vals:
                return _error(f"No valid fields to update.")

            stage.write(vals)
            _logger.info("project_api: Updated task stage id=%s", stage_id)
            return _success(_serialize_task_stage(stage))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/task_stages/<int:stage_id>', type='http', auth='public', methods=['DELETE'], csrf=False)
    def delete_task_stage(self, stage_id, **kwargs):
        """
        DELETE /api/task_stages/<stage_id>
        """
        try:
            uid = _authenticate_api()
            stage = request.env['project.task.type'].with_user(uid).browse(stage_id)
            if not stage.exists():
                return _error(f"Task stage with id={stage_id} not found.", status=404)

            stage_name = stage.name
            stage.unlink()
            _logger.info("project_api: Deleted task stage id=%s name=%s", stage_id, stage_name)
            return _success({'deleted': True, 'id': stage_id, 'name': stage_name})

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    def _move_task_stage_impl(self, kwargs):
        """Shared handler for moving a task to another stage with a brief response."""
        uid = _authenticate_api()
        body = _parse_body()
        if body is None:
            return _error("Invalid JSON body.", status=400)

        task_id = body.get('task_id') or kwargs.get('task_id')
        task_name = str(
            body.get('task_name') or body.get('name') or kwargs.get('task_name') or kwargs.get('name') or ''
        ).strip()
        project_id = body.get('project_id') or kwargs.get('project_id')
        project_name = str(
            body.get('project_name') or body.get('project') or kwargs.get('project_name') or kwargs.get('project') or ''
        ).strip()
        stage_id = body.get('stage_id') or kwargs.get('stage_id')
        stage_name = str(
            body.get('stage_name') or body.get('target_stage') or body.get('stage')
            or kwargs.get('stage_name') or kwargs.get('target_stage') or kwargs.get('stage') or ''
        ).strip()
        current_stage = str(body.get('current_stage') or body.get('from_stage') or kwargs.get('current_stage') or '').strip()
        assignee_name = str(body.get('assigned_user_name') or body.get('assignee') or kwargs.get('assigned_user_name') or '').strip()

        if not task_id and (not task_name or (not project_id and not project_name)):
            return _error(
                "Please provide 'task_name' and the project it belongs to ('project_name' or 'project_id') — or pass 'task_id'.",
                status=400,
            )

        if not stage_id and not stage_name:
            return _error("Please provide the target stage ('stage_name' or 'stage_id').", status=400)

        project = None
        if project_id or project_name:
            project, proj_err = _resolve_project_by_id_or_name(uid, project_id=project_id, project_name=project_name)
            if proj_err:
                return proj_err

        Task = request.env['project.task'].with_user(uid)
        if task_id:
            try:
                tid = int(task_id)
            except (TypeError, ValueError):
                return _error(f"Invalid task_id '{task_id}'. Must be an integer.", status=400)
            task = Task.browse(tid)
            if not task.exists():
                return _error(f"Task with id={tid} not found.", status=404)
            if project and task.project_id.id != project.id:
                return _error(
                    f"Task #{tid} ('{task.name}') belongs to project '{task.project_id.name if task.project_id else 'None'}', not '{project.name}'.",
                    status=400,
                )
        else:
            extra_filters = [('project_id', '=', project.id), ('active', '=', True)]
            if current_stage:
                extra_filters.append(('stage_id.name', 'ilike', current_stage))
            if assignee_name:
                extra_filters.append(('user_ids.name', 'ilike', assignee_name))

            tasks = Task.search([('name', '=ilike', task_name)] + extra_filters, order='id desc')
            if not tasks:
                tasks = Task.search([('name', 'ilike', task_name)] + extra_filters, order='id desc')

            if not tasks:
                return _error(f"Task '{task_name}' not found in project '{project.name}'.", status=404)

            if len(tasks) > 1:
                candidates = [
                    {
                        'task_id': t.id,
                        'task_name': t.name,
                        'stage': t.stage_id.name if t.stage_id else None,
                        'assignees': [u.name for u in t.user_ids],
                        'deadline': str(t.date_deadline) if t.date_deadline else None,
                    }
                    for t in tasks[:10]
                ]
                return _error(
                    f"Found {len(tasks)} tasks matching '{task_name}' in '{project.name}'. "
                    "Pass 'task_id' (or narrow with 'current_stage' / 'assigned_user_name').",
                    status=409,
                    extra={'candidates': candidates},
                )
            task = tasks

        target_project = task.project_id or project
        stage_domain = ['|', ('project_ids', '=', False), ('project_ids', 'in', [target_project.id])] if target_project else []
        all_stages = request.env['project.task.type'].with_user(uid).search(stage_domain, order='sequence asc, id asc')

        if stage_id:
            try:
                sid = int(stage_id)
            except (TypeError, ValueError):
                return _error(f"Invalid stage_id '{stage_id}'. Must be an integer.", status=400)
            stage = request.env['project.task.type'].with_user(uid).browse(sid)
            if not stage.exists():
                return _error(f"Stage with id={sid} not found.", status=404)
        else:
            target_clean = stage_name.lower().replace(' ', '').replace('-', '').replace('_', '')
            stage = next(
                (s for s in all_stages if (s.name or '').lower().replace(' ', '').replace('-', '').replace('_', '') == target_clean),
                None,
            )
            if not stage:
                available = [s.name for s in all_stages]
                return _error(
                    f"Stage '{stage_name}' not found. Available stages: {available}",
                    status=404,
                    extra={'available_stages': available},
                )

        previous_stage = task.stage_id.name if task.stage_id else None
        task.write({'stage_id': stage.id})
        _logger.info("project_api: Moved task id=%s from '%s' to '%s'", task.id, previous_stage, stage.name)

        return _success({
            'moved': True,
            'task_id': task.id,
            'task_name': task.name,
            'project_id': target_project.id if target_project else None,
            'project_name': target_project.name if target_project else None,
            'previous_stage': previous_stage,
            'stage_id': stage.id,
            'stage_name': stage.name,
        })

    @http.route('/api/task_stages/move_task', type='http', auth='public', methods=['PUT'], csrf=False)
    def move_task_stage(self, **kwargs):
        """
        PUT /api/task_stages/move_task
        Move a task to a target stage by task name and project name (or task_id).
        Body (JSON):
            {
                "task_name": "Testing",
                "project_name": "Youtube",
                "stage_name": "Done"
            }
        Returns a brief confirmation payload.
        """
        try:
            return self._move_task_stage_impl(kwargs)
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # TASK endpoints
    # -----------------------------------------------------------------------

    def _get_tasks_for_project_impl(self, kwargs, default_brief=False):
        """Fetch tasks scoped to a project with status filtering and counts."""
        uid = _authenticate_api()

        project_id = kwargs.get('project_id')
        project_name = str(kwargs.get('project_name') or kwargs.get('project') or '').strip()

        if not project_id and not project_name:
            return _error(
                "Please specify a project first using 'project_id' or 'project_name' "
                "(e.g. ?project_name=Task Management&status=pending). "
                "Fetching all tasks across every project is disabled.",
                status=400,
            )

        project, proj_err = _resolve_project_by_id_or_name(uid, project_id=project_id, project_name=project_name)
        if proj_err:
            return proj_err

        status_key, status_err = _normalize_status_filter(kwargs.get('status'))
        if status_err:
            return status_err

        domain = [('active', '=', True), ('project_id', '=', project.id)]
        name_filter = str(kwargs.get('name') or '').strip()
        if name_filter:
            domain.append(('name', 'ilike', name_filter))

        Task = request.env['project.task'].with_user(uid)
        read_fields = ['id', 'stage_id', 'state', 'date_deadline']
        if 'is_closed' in Task._fields:
            read_fields.append('is_closed')
        if 'task_progress' in Task._fields:
            read_fields.append('task_progress')

        stage_name_map, stage_fold_map, stage_closed_map = _get_stage_maps()
        today_date = fields.Date.context_today(Task)
        task_rows = Task.search_read(domain, read_fields, order='id asc')

        summary = {
            'total_tasks': 0,
            'pending': 0,
            'not_started': 0,
            'in_progress': 0,
            'blocked': 0,
            'overdue': 0,
            'due_today': 0,
            'completed': 0,
            'cancelled': 0,
        }
        matched_ids = []

        for row in task_rows:
            flags = _classify_task_dict(row, stage_name_map, stage_fold_map, stage_closed_map, today_date)
            summary['total_tasks'] += 1
            if flags['is_pending']:
                summary['pending'] += 1
            if flags['is_not_started']:
                summary['not_started'] += 1
            if flags['is_in_progress']:
                summary['in_progress'] += 1
            if flags['is_blocked']:
                summary['blocked'] += 1
            if flags['is_overdue']:
                summary['overdue'] += 1
            if flags['is_due_today']:
                summary['due_today'] += 1
            if flags['is_done']:
                summary['completed'] += 1
            if flags['is_cancelled']:
                summary['cancelled'] += 1

            if _matches_status(status_key, flags):
                matched_ids.append(row['id'])

        count_only = _is_true_flag(kwargs.get('count_only')) or _is_true_flag(kwargs.get('summary_only'))
        if count_only:
            return _success({
                'project': {'id': project.id, 'name': project.name},
                'status_filter': status_key,
                'matched_count': len(matched_ids),
                'summary': summary,
            })

        try:
            limit = max(1, min(int(kwargs.get('limit', 50)), 200))
            offset = max(0, int(kwargs.get('offset', 0)))
        except (TypeError, ValueError):
            return _error("'limit' and 'offset' must be integers.", status=400)

        page_ids = matched_ids[offset:offset + limit]
        tasks = Task.browse(page_ids) if page_ids else Task.browse()
        use_brief = _is_true_flag(kwargs.get('brief')) if 'brief' in kwargs else default_brief
        serializer = _serialize_task_brief if use_brief else _serialize_task

        return _success({
            'project': {'id': project.id, 'name': project.name},
            'status_filter': status_key,
            'total': len(matched_ids),
            'limit': limit,
            'offset': offset,
            'summary': summary,
            'tasks': [serializer(t) for t in tasks],
        })

    @http.route('/api/tasks', type='http', auth='public', methods=['GET'], csrf=False)
    def get_tasks(self, **kwargs):
        """
        GET /api/tasks
        Requires project_id or project_name (to prevent returning 9k+ tasks).
        Query params:
            ?project_id=<int>   (required unless project_name is given)
            ?project_name=<str> (required unless project_id is given)
            ?status=<str>       - all|pending|not_started|in_progress|blocked|overdue|due_today|completed|cancelled
            ?name=<str>         - filter by task name (ilike)
            ?count_only=1       - return counts/summary without task list
            ?brief=1            - return compact task objects
            ?limit=<int>        - max records (default 50, max 200)
            ?offset=<int>       - pagination offset (default 0)
        """
        try:
            return self._get_tasks_for_project_impl(kwargs, default_brief=False)
        except Exception as e:
            return _error(str(e), status=500)

    @http.route('/api/tasks/status', type='http', auth='public', methods=['GET'], csrf=False)
    def get_tasks_by_status(self, **kwargs):
        """
        GET /api/tasks/status
        Same filters as GET /api/tasks, defaulting to brief task payloads for voice/AI use.
        """
        try:
            return self._get_tasks_for_project_impl(kwargs, default_brief=True)
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/tasks/<int:task_id>', type='http', auth='public', methods=['GET'], csrf=False)
    def get_task(self, task_id, **kwargs):
        """
        GET /api/tasks/<task_id>
        Returns a single task by ID.
        """
        try:
            uid = _authenticate_api()
            task = request.env['project.task'].with_user(uid).browse(task_id)
            if not task.exists():
                return _error(f"Task with id={task_id} not found.", status=404)
            return _success(_serialize_task(task))
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/tasks', type='http', auth='public', methods=['POST'], csrf=False)
    def create_task(self, **kwargs):
        """
        POST /api/tasks
        Body (JSON):
            {
                "name": "Task Title",                            (required)
                "project_id": <int>,                             (required - or project_name)
                "project_name": "str",                           (optional, alternative to project_id)
                "tag_name": "Urgent",                            (optional, single tag string)
                "tag_id": <int>,                                 (optional, single tag ID)
                "description": "...",                            (optional)
                "user_ids": [<int>, <int>, ...],                 (optional, list of user IDs to assign - supports multiple)
                "assigned_user_names": ["Name1", "Name2", ...],  (optional, list of user names - supports multiple)
                "date_deadline": "YYYY-MM-DD",                   (optional)
                "priority": "0" or "1",                          (optional, 0=Normal, 1=High)
                "department_id": <int>,                          (optional)
                "department_name": "str"                         (optional)
            }

        Examples for assigning multiple users:
            {"assigned_user_names": ["John Doe", "Jane Smith", "Bob Wilson"]}
            {"user_ids": [5, 12, 23]}
            {"assigned_user_names": "John Doe, Jane Smith, Bob Wilson"}  (comma-separated string also works)
        """
        try:
            uid = _authenticate_api()
            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")

            name = body.get('name', '').strip()
            if not name:
                return _error("'name' field is required.")

            project_id = body.get('project_id')
            project_name = body.get('project_name')

            if not project_id and not project_name:
                return _error("'project_id' or 'project_name' field is required.")

            if project_name and not project_id:
                proj = request.env['project.project'].with_user(uid).search([('name', 'ilike', project_name.strip())], limit=1)
                if not proj:
                    return _error(f"Project '{project_name}' not found.", status=404)
                project_id = proj.id

            # Validate project exists
            project = request.env['project.project'].with_user(uid).browse(int(project_id))
            if not project.exists():
                return _error(f"Project with id={project_id} not found.", status=404)

            # Validate mandatory single tag field
            tag_name_val = body.get('tag_name') or body.get('tag') or body.get('tag_names') or body.get('tags')
            tag_id_val = body.get('tag_id') or body.get('tag_ids') or body.get('single_tag_id')

            selected_tag_id = None

            if tag_name_val:
                if isinstance(tag_name_val, list):
                    if len(tag_name_val) > 1:
                        return _error("Only one tag can be assigned to a task.")
                    tag_name_str = str(tag_name_val[0]).strip() if tag_name_val else ''
                else:
                    tag_name_str = str(tag_name_val).strip()

                if tag_name_str:
                    tag = request.env['project.tags'].with_user(uid).search([('name', '=ilike', tag_name_str)], limit=1)
                    if not tag:
                        user_rec = request.env['res.users'].sudo().browse(uid)
                        if not _can_manage_tags(user_rec):
                            return _error(f"Tag '{tag_name_str}' does not exist. Only Administrators and assigned Managers can create new tags.", status=403)
                        tag = request.env['project.tags'].sudo().create({'name': tag_name_str})
                    selected_tag_id = tag.id
            elif tag_id_val:
                if isinstance(tag_id_val, list):
                    if len(tag_id_val) > 1:
                        return _error("Only one tag can be assigned to a task.")
                    selected_tag_id = int(tag_id_val[0]) if tag_id_val else None
                elif str(tag_id_val).isdigit():
                    selected_tag_id = int(tag_id_val)

            vals = {
                'name': name,
                'project_id': int(project_id),
            }
            if selected_tag_id:
                vals['tag_ids'] = [(6, 0, [selected_tag_id])]

            if 'description' in body:
                vals['description'] = body['description']
            if 'department_id' in body and body['department_id']:
                vals['department_id'] = int(body['department_id'])
            elif 'department_name' in body and body['department_name']:
                dept_name = body['department_name'].strip()
                dept = request.env['hr.department'].with_user(uid).search([('name', '=ilike', dept_name)], limit=1)
                if not dept:
                    return _error(f"Department '{dept_name}' not found.", status=404)
                vals['department_id'] = dept.id

            # Default department based on authenticated user (for managers and regular users, not admin)
            if 'department_id' not in vals:
                auth_user = request.env['res.users'].sudo().browse(uid)
                if not _is_admin(auth_user) and hasattr(auth_user, 'department_id') and auth_user.department_id:
                    vals['department_id'] = auth_user.department_id.id
            if 'date_deadline' in body:
                vals['date_deadline'] = body['date_deadline']
            if 'priority' in body:
                vals['priority'] = str(body['priority'])
            if 'user_ids' in body and isinstance(body['user_ids'], list):
                vals['user_ids'] = [(6, 0, [int(uid) for uid in body['user_ids']])]
            elif 'assigned_user_names' in body:
                names_input = body['assigned_user_names']
                if isinstance(names_input, str):
                    names_list = [n.strip() for n in names_input.split(',')]
                elif isinstance(names_input, list):
                    names_list = names_input
                else:
                    names_list = []
                
                if names_list:
                    assigned_user_ids = []
                    missing_names = []
                    for user_name in names_list:
                        if not user_name:
                            continue
                        user = request.env['res.users'].with_user(uid).search([('name', '=ilike', user_name.strip())], limit=1)
                        if user:
                            assigned_user_ids.append(user.id)
                        else:
                            missing_names.append(user_name)
                    if missing_names:
                        return _error(f"Users with names {missing_names} not found.", status=404)
                    vals['user_ids'] = [(6, 0, assigned_user_ids)]

            task = request.env['project.task'].with_user(uid).create(vals)
            _logger.info("project_api: Created task id=%s name=%s", task.id, task.name)
            return _success(_serialize_task(task))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route(['/api/tasks/<int:task_id>', '/api/tasks'], type='http', auth='public', methods=['PUT'], csrf=False)
    def update_task(self, task_id=None, **kwargs):
        """
        PUT /api/tasks/<task_id> or PUT /api/tasks
        Body (JSON): any subset of task fields to update.
            {
                "task_id": <int>,                                (required if not in URL)
                "name": "New Title",
                "description": "...",
                "project_id": <int>,
                "tag_name": "Bug",
                "user_ids": [<int>, <int>, ...],                 (list of user IDs - supports multiple)
                "assigned_user_names": ["Name1", "Name2", ...],  (list of user names - supports multiple)
                "date_deadline": "YYYY-MM-DD",
                "priority": "0" or "1",
                "stage_id": <int>,
                "department_id": <int>,
                "department_name": "str"
            }

        Examples for assigning multiple users:
            {"assigned_user_names": ["John Doe", "Jane Smith", "Bob Wilson"]}
            {"user_ids": [5, 12, 23]}
            {"assigned_user_names": "John Doe, Jane Smith, Bob Wilson"}  (comma-separated string also works)
        """
        try:
            uid = _authenticate_api()
            
            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")
                
            if task_id is None:
                task_id = body.get('task_id')
                if not task_id:
                    return _error("task_id is required either in URL or JSON body.", status=400)
            
            task = request.env['project.task'].with_user(uid).browse(int(task_id))
            if not task.exists():
                return _error(f"Task with id={task_id} not found.", status=404)

            if not body:
                return _error("No fields provided to update.")

            vals = {}
            simple_fields = ['name', 'description', 'project_id', 'department_id', 'date_deadline', 'priority', 'stage_id', 'active']
            for field in simple_fields:
                if field in body:
                    vals[field] = body[field]

            if 'department_name' in body:
                dept_name = body['department_name'].strip()
                dept = request.env['hr.department'].with_user(uid).search([('name', '=ilike', dept_name)], limit=1)
                if not dept:
                    return _error(f"Department '{dept_name}' not found.", status=404)
                vals['department_id'] = dept.id

            # Handle single tag update
            tag_name_val = body.get('tag_name') or body.get('tag') or body.get('tag_names') or body.get('tags')
            tag_id_val = body.get('tag_id') or body.get('tag_ids') or body.get('single_tag_id')

            if tag_name_val:
                if isinstance(tag_name_val, list):
                    if len(tag_name_val) > 1:
                        return _error("Only one tag can be assigned to a task.")
                    tag_name_str = str(tag_name_val[0]).strip() if tag_name_val else ''
                else:
                    tag_name_str = str(tag_name_val).strip()

                if tag_name_str:
                    tag = request.env['project.tags'].with_user(uid).search([('name', '=ilike', tag_name_str)], limit=1)
                    if not tag:
                        user_rec = request.env['res.users'].sudo().browse(uid)
                        if not _can_manage_tags(user_rec):
                            return _error(f"Tag '{tag_name_str}' does not exist. Only Administrators and assigned Managers can create new tags.", status=403)
                        tag = request.env['project.tags'].sudo().create({'name': tag_name_str})
                    vals['tag_ids'] = [(6, 0, [tag.id])]
            elif tag_id_val:
                if isinstance(tag_id_val, list):
                    if len(tag_id_val) > 1:
                        return _error("Only one tag can be assigned to a task.")
                    tid = int(tag_id_val[0]) if tag_id_val else None
                elif str(tag_id_val).isdigit():
                    tid = int(tag_id_val)
                else:
                    tid = None
                if tid:
                    vals['tag_ids'] = [(6, 0, [tid])]

            # Handle many2many user_ids separately
            if 'user_ids' in body and isinstance(body['user_ids'], list):
                vals['user_ids'] = [(6, 0, [int(uid) for uid in body['user_ids']])]
            elif 'assigned_user_names' in body:
                names_input = body['assigned_user_names']
                if isinstance(names_input, str):
                    names_list = [n.strip() for n in names_input.split(',')]
                elif isinstance(names_input, list):
                    names_list = names_input
                else:
                    names_list = []
                
                if names_list:
                    assigned_user_ids = []
                    missing_names = []
                    for user_name in names_list:
                        if not user_name:
                            continue
                        user = request.env['res.users'].with_user(uid).search([('name', '=ilike', user_name.strip())], limit=1)
                        if user:
                            assigned_user_ids.append(user.id)
                        else:
                            missing_names.append(user_name)
                    if missing_names:
                        return _error(f"Users with names {missing_names} not found.", status=404)
                    vals['user_ids'] = [(6, 0, assigned_user_ids)]

            if not vals:
                return _error(f"No valid fields to update.")

            task.write(vals)
            _logger.info("project_api: Updated task id=%s", task_id)
            return _success(_serialize_task(task))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route(['/api/tasks/<int:task_id>', '/api/tasks'], type='http', auth='public', methods=['DELETE'], csrf=False)
    def delete_task(self, task_id=None, **kwargs):
        """
        DELETE /api/tasks/<task_id>
        DELETE /api/tasks?task_id=<id>
        DELETE /api/tasks?task_name=<str>&project_name=<str>[&force=1]
        Permanently deletes task(s) by ID or by task name + project (accepts query params or JSON body).
        """
        try:
            uid = _authenticate_api()
            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.", status=400)

            Task = request.env['project.task'].with_user(uid)

            raw_id = task_id if task_id is not None else (
                kwargs.get('task_id') or kwargs.get('id') or body.get('task_id') or body.get('id')
            )
            task_name = str(
                kwargs.get('task_name') or kwargs.get('name') or body.get('task_name') or body.get('name') or ''
            ).strip()
            project_id = kwargs.get('project_id') or body.get('project_id')
            project_name = str(
                kwargs.get('project_name') or kwargs.get('project') or body.get('project_name') or body.get('project') or ''
            ).strip()
            current_stage = str(
                kwargs.get('current_stage') or kwargs.get('stage_name') or body.get('current_stage') or ''
            ).strip()
            assignee_name = str(
                kwargs.get('assigned_user_name') or kwargs.get('assignee') or body.get('assigned_user_name') or ''
            ).strip()

            if raw_id is not None and str(raw_id).strip() != '':
                try:
                    tid = int(raw_id)
                except (TypeError, ValueError):
                    return _error(f"Invalid task_id '{raw_id}'. Must be an integer.", status=400)

                task = Task.browse(tid)
                if not task.exists():
                    return _error(f"Task with id={tid} not found.", status=404)
                tasks = task
            elif task_name:
                if not project_id and not project_name:
                    return _error(
                        "Please provide the project it belongs to ('project_name' or 'project_id') along with 'task_name' — or pass 'task_id'.",
                        status=400,
                    )

                project, proj_err = _resolve_project_by_id_or_name(
                    uid, project_id=project_id, project_name=project_name
                )
                if proj_err:
                    return proj_err

                domain = [
                    ('name', '=ilike', task_name),
                    ('project_id', '=', project.id),
                    ('active', '=', True),
                ]
                if current_stage:
                    domain.append(('stage_id.name', 'ilike', current_stage))
                if assignee_name:
                    domain.append(('user_ids.name', 'ilike', assignee_name))

                tasks = Task.search(domain, order='id desc')
                if not tasks:
                    return _error(f"No task named '{task_name}' found in project '{project.name}'.", status=404)

                force = _is_true_flag(kwargs.get('force') if 'force' in kwargs else body.get('force'))
                if len(tasks) > 1 and not force:
                    candidates = [
                        {
                            'task_id': t.id,
                            'task_name': t.name,
                            'stage': t.stage_id.name if t.stage_id else None,
                            'assignees': [u.name for u in t.user_ids],
                            'deadline': str(t.date_deadline) if t.date_deadline else None,
                        }
                        for t in tasks[:10]
                    ]
                    return _error(
                        f"Found {len(tasks)} tasks named '{task_name}' in '{project.name}'. "
                        "Pass 'task_id' (or narrow with 'current_stage' / 'assigned_user_name', or pass 'force=1' to delete all matches).",
                        status=409,
                        extra={'candidates': candidates},
                    )
            else:
                return _error(
                    "Please provide 'task_id' or both 'task_name' and 'project_name' ('project_id').",
                    status=400,
                )

            deleted_items = []
            for task in tasks:
                tid = task.id
                tname = task.name
                pname = task.project_id.name if task.project_id else None

                # Force delete timesheets associated with this task to avoid UserError
                if 'task_id' in request.env['account.analytic.line']._fields:
                    timesheets = request.env['account.analytic.line'].with_user(uid).search([
                        ('task_id', '=', tid)
                    ])
                    if timesheets:
                        timesheets.unlink()

                task.unlink()
                _logger.info("project_api: Deleted task id=%s name=%s", tid, tname)
                deleted_items.append({'id': tid, 'name': tname, 'project_name': pname})

            if len(deleted_items) == 1:
                return _success({'deleted': True, **deleted_items[0]})

            return _success({
                'deleted': True,
                'count': len(deleted_items),
                'deleted_tasks': deleted_items,
            })

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # TAG endpoints
    # -----------------------------------------------------------------------

    @http.route('/api/tags', type='http', auth='public', methods=['GET'], csrf=False)
    def get_tags(self, **kwargs):
        """
        GET /api/tags
        Optional query params:
            ?name=<str>    - filter by tag name (ilike)
            ?limit=<int>   - max records (default 100)
            ?offset=<int>  - pagination offset (default 0)
        """
        try:
            uid = _authenticate_api()
            domain = []

            name_filter = kwargs.get('name')
            if name_filter:
                domain.append(('name', 'ilike', name_filter))

            limit = int(kwargs.get('limit', 100))
            offset = int(kwargs.get('offset', 0))

            tags = request.env['project.tags'].with_user(uid).search(
                domain, limit=limit, offset=offset, order='name asc'
            )
            total = request.env['project.tags'].with_user(uid).search_count(domain)

            return _success({
                'total': total,
                'limit': limit,
                'offset': offset,
                'tags': [_serialize_tag(t) for t in tags],
            })
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/tags/<int:tag_id>', type='http', auth='public', methods=['GET'], csrf=False)
    def get_tag(self, tag_id, **kwargs):
        """
        GET /api/tags/<tag_id>
        Returns a single tag by ID.
        """
        try:
            uid = _authenticate_api()
            tag = request.env['project.tags'].with_user(uid).browse(tag_id)
            if not tag.exists():
                return _error(f"Tag with id={tag_id} not found.", status=404)
            return _success(_serialize_tag(tag))
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/tags', type='http', auth='public', methods=['POST'], csrf=False)
    def create_tag(self, **kwargs):
        """
        POST /api/tags
        Body (JSON):
            {
                "name": "Tag Name",    (required)
                "color": <int>         (optional)
            }
        Requires Administrator or assigned Manager access.
        """
        try:
            uid = _authenticate_api()
            user_rec = request.env['res.users'].sudo().browse(uid)
            if not _can_manage_tags(user_rec):
                return _error("Access Denied: Only Administrators and assigned Managers can create tags.", status=403)

            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")

            name = body.get('name', '').strip()
            if not name:
                return _error("'name' field is required.")

            vals = {'name': name}
            if 'color' in body:
                vals['color'] = int(body['color'])

            tag = request.env['project.tags'].with_user(uid).create(vals)
            _logger.info("project_api: Created tag id=%s name=%s", tag.id, tag.name)
            return _success(_serialize_tag(tag))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/tags/<int:tag_id>', type='http', auth='public', methods=['PUT'], csrf=False)
    def update_tag(self, tag_id, **kwargs):
        """
        PUT /api/tags/<tag_id>
        Body (JSON):
            {
                "name": "Updated Tag Name",
                "color": <int>
            }
        Requires Administrator or assigned Manager access.
        """
        try:
            uid = _authenticate_api()
            user_rec = request.env['res.users'].sudo().browse(uid)
            if not _can_manage_tags(user_rec):
                return _error("Access Denied: Only Administrators and assigned Managers can update tags.", status=403)

            tag = request.env['project.tags'].with_user(uid).browse(tag_id)
            if not tag.exists():
                return _error(f"Tag with id={tag_id} not found.", status=404)

            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")
            if not body:
                return _error("No fields provided to update.")

            vals = {}
            if 'name' in body:
                vals['name'] = body['name'].strip()
            if 'color' in body:
                vals['color'] = int(body['color'])

            if not vals:
                return _error("No valid fields to update.")

            tag.write(vals)
            _logger.info("project_api: Updated tag id=%s", tag_id)
            return _success(_serialize_tag(tag))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/tags/<int:tag_id>', type='http', auth='public', methods=['DELETE'], csrf=False)
    def delete_tag(self, tag_id, **kwargs):
        """
        DELETE /api/tags/<tag_id>
        Permanently deletes a tag by ID.
        Requires Administrator or assigned Manager access.
        """
        try:
            uid = _authenticate_api()
            user_rec = request.env['res.users'].sudo().browse(uid)
            if not _can_manage_tags(user_rec):
                return _error("Access Denied: Only Administrators and assigned Managers can delete tags.", status=403)

            tag = request.env['project.tags'].with_user(uid).browse(tag_id)
            if not tag.exists():
                return _error(f"Tag with id={tag_id} not found.", status=404)

            tag_name = tag.name
            tag.unlink()
            _logger.info("project_api: Deleted tag id=%s name=%s", tag_id, tag_name)
            return _success({'deleted': True, 'id': tag_id, 'name': tag_name})

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # DEPARTMENT endpoints
    # -----------------------------------------------------------------------

    @http.route('/api/departments', type='http', auth='public', methods=['GET'], csrf=False)
    def get_departments(self, **kwargs):
        """
        GET /api/departments
        Optional query params:
            ?name=<str>    - filter by department name (ilike)
            ?limit=<int>   - max records (default 100)
            ?offset=<int>  - pagination offset (default 0)
        """
        try:
            uid = _authenticate_api()
            domain = [('active', '=', True)]

            name_filter = kwargs.get('name')
            if name_filter:
                domain.append(('name', 'ilike', name_filter))

            limit = int(kwargs.get('limit', 100))
            offset = int(kwargs.get('offset', 0))

            departments = request.env['hr.department'].with_user(uid).search(
                domain, limit=limit, offset=offset, order='name asc'
            )
            total = request.env['hr.department'].with_user(uid).search_count(domain)

            return _success({
                'total': total,
                'limit': limit,
                'offset': offset,
                'departments': [_serialize_department(d) for d in departments],
            })
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/departments', type='http', auth='public', methods=['POST'], csrf=False)
    def create_department(self, **kwargs):
        """
        POST /api/departments
        Body:
            {
                "name": "Dept Name",
                "manager_user_id": <int> (optional)
            }
        """
        try:
            uid = _authenticate_api()
            body = _parse_body()
            if body is None:
                return _error("Invalid JSON body.")

            name = body.get('name', '').strip()
            if not name:
                return _error("'name' field is required.")

            vals = {'name': name}
            
            if 'manager_user_id' in body:
                vals['manager_user_id'] = int(body['manager_user_id'])
            if 'parent_id' in body:
                vals['parent_id'] = int(body['parent_id'])

            department = request.env['hr.department'].with_user(uid).create(vals)
            _logger.info("project_api: Created department id=%s name=%s", department.id, department.name)
            return _success(_serialize_department(department))

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # LOOKUP endpoints  (use these to find valid IDs for partner_id / user_id)
    # -----------------------------------------------------------------------

    @http.route('/api/partners', type='http', auth='public', methods=['GET'], csrf=False)
    def get_partners(self, **kwargs):
        """
        GET /api/partners
        Returns all active partners (contacts / customers) with their IDs.
        Optional query params:
            ?name=<str>    - filter by partner name (ilike)
            ?limit=<int>   - max records (default 100)
            ?offset=<int>  - pagination offset (default 0)
        """
        try:
            uid = _authenticate_api()
            domain = [('active', '=', True)]

            name_filter = kwargs.get('name')
            if name_filter:
                domain.append(('name', 'ilike', name_filter))

            limit = int(kwargs.get('limit', 100))
            offset = int(kwargs.get('offset', 0))

            partners = request.env['res.partner'].with_user(uid).search(
                domain, limit=limit, offset=offset, order='name asc'
            )
            total = request.env['res.partner'].with_user(uid).search_count(domain)

            data = [
                {
                    'id': p.id,
                    'name': p.name,
                    'email': p.email or '',
                    'phone': p.phone or '',
                    'company_name': p.company_name or '',
                    'is_company': p.is_company,
                }
                for p in partners
            ]

            return _success({'total': total, 'limit': limit, 'offset': offset, 'partners': data})

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/users', type='http', auth='public', methods=['GET'], csrf=False)
    def get_users(self, **kwargs):
        """
        GET /api/users
        Returns all active internal users with their IDs.
        Optional query params:
            ?name=<str>    - filter by user name (ilike)
            ?limit=<int>   - max records (default 100)
            ?offset=<int>  - pagination offset (default 0)
        """
        try:
            uid = _authenticate_api()
            # Internal users only (share=False excludes portal/public users)
            domain = [('active', '=', True), ('share', '=', False)]

            name_filter = kwargs.get('name')
            if name_filter:
                domain.append(('name', 'ilike', name_filter))

            limit = int(kwargs.get('limit', 100))
            offset = int(kwargs.get('offset', 0))

            users = request.env['res.users'].with_user(uid).search(
                domain, limit=limit, offset=offset, order='name asc'
            )
            total = request.env['res.users'].with_user(uid).search_count(domain)

            data = [
                {
                    'id': u.id,
                    'name': u.name,
                    # 'login': u.login,
                    # 'email': u.email or '',
                }
                for u in users
            ]

            return _success({'total': total, 'limit': limit, 'offset': offset, 'users': data})

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route('/api/all_users', type='http', auth='public', methods=['GET'], csrf=False)
    def get_all_users(self, **kwargs):
        """
        GET /api/all_users
        Returns all active users (internal and portal) with detailed profile info.
        Optional query params:
            ?name=<str>    - filter by user name (ilike)
            ?limit=<int>   - max records (default 100)
            ?offset=<int>  - pagination offset (default 0)
        """
        try:
            uid = _authenticate_api()
            domain = [('active', '=', True)]

            name_filter = kwargs.get('name')
            if name_filter:
                domain.append(('name', 'ilike', name_filter))

            limit = int(kwargs.get('limit', 100))
            offset = int(kwargs.get('offset', 0))

            users = request.env['res.users'].with_user(uid).search(
                domain, limit=limit, offset=offset, order='name asc'
            )
            total = request.env['res.users'].with_user(uid).search_count(domain)

            data = [_serialize_user_profile(u) for u in users]

            return _success({'total': total, 'limit': limit, 'offset': offset, 'users': data})

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # AI Helper Endpoints
    # -----------------------------------------------------------------------

    @http.route('/api/ai/project_status', type='http', auth='public', methods=['GET'], csrf=False)
    def get_ai_project_status(self, **kwargs):
        """
        GET /api/ai/project_status
        Query Params:
            ?project_name=<str>
        Returns tasks grouped by stage for a specific project.
        """
        try:
            uid = _authenticate_api()
            project_name = kwargs.get('project_name', '').strip()
            if not project_name:
                return _error("project_name is required.", status=400)

            project = request.env['project.project'].with_user(uid).search([('name', '=ilike', project_name)], limit=1)
            if not project:
                return _error(f"Project '{project_name}' not found.", status=404)

            tasks = request.env['project.task'].with_user(uid).search([('project_id', '=', project.id)])
            
            # Group tasks by stage
            stages_dict = {}
            for task in tasks:
                stage_name = task.stage_id.name if task.stage_id else 'No Stage'
                if stage_name not in stages_dict:
                    stages_dict[stage_name] = []
                stages_dict[stage_name].append(_serialize_task(task))
            
            result = {
                'project_id': project.id,
                'project_name': project.name,
                'stages': [{'stage_name': k, 'tasks': v} for k, v in stages_dict.items()]
            }
            return _success(result)
        except Exception as e:
            return _error(str(e), status=500)

    @http.route('/api/ai/move_task', type='http', auth='public', methods=['PUT'], csrf=False)
    def move_ai_task(self, **kwargs):
        """
        PUT /api/ai/move_task
        Delegates to the same brief stage-move logic as PUT /api/task_stages/move_task.
        """
        try:
            return self._move_task_stage_impl(kwargs)
        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------
    # ANALYTICS endpoints
    # -----------------------------------------------------------------------

    @http.route(['/api/analytics/tasks', '/api/analytics/pending_tasks'], type='http', auth='public', methods=['GET'], csrf=False)
    def get_analytics_tasks(self, **kwargs):
        """
        GET /api/analytics/tasks
        Analytics endpoint (scoped by the authenticated user's Odoo task permissions).
        - Default (no group_by / include_details): returns ONLY numbers.
        - ?group_by=department (or department_wise=1): adds department-wise breakdown.
        - ?group_by=person (or person_wise=1): adds person-wise breakdown.
        - ?group_by=both: adds both department-wise and person-wise breakdowns.
        - ?include_details=1 (or details=1): adds paginated task details (default status=pending).
        Optional filters:
            ?status=pending|not_started|in_progress|blocked|overdue|due_today|completed|cancelled|all
            ?date_range=all|today|7d|30d|90d|this_month|last_month|this_year
            ?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD
            ?department_id=<int> / ?department_name=<str>
            ?employee_id=<int> / ?user_id=<int> / ?employee_name=<str> / ?user_name=<str>
            ?project_id=<int> / ?project_name=<str>
            ?limit=<int> (default 50, max 200), ?offset=<int> (default 0)
        """
        try:
            uid = _authenticate_api()

            group_by = str(kwargs.get('group_by') or 'none').strip().lower()
            if group_by not in ('none', 'department', 'person', 'employee', 'assignee', 'user', 'both', 'all'):
                return _error(
                    f"Invalid group_by '{group_by}'. Use: none, department, person, or both.",
                    status=400,
                )

            want_dept = group_by in ('department', 'both', 'all') or _is_true_flag(kwargs.get('department_wise'))
            want_person = group_by in ('person', 'employee', 'assignee', 'user', 'both', 'all') or _is_true_flag(kwargs.get('person_wise'))
            include_details = _is_true_flag(kwargs.get('include_details')) or _is_true_flag(kwargs.get('details'))

            raw_status = kwargs.get('status') if kwargs.get('status') is not None else ('pending' if include_details else 'all')
            status_key, status_err = _normalize_status_filter(raw_status)
            if status_err:
                return status_err

            Task = request.env['project.task'].with_user(uid)
            today_date = fields.Date.context_today(Task)

            start_date, end_date, date_err = _compute_date_bounds(
                kwargs.get('date_range', 'all'),
                kwargs.get('date_from'),
                kwargs.get('date_to'),
                today_date,
            )
            if date_err:
                return date_err

            domain = [('active', '=', True)]
            applied_filters = {
                'date_range': kwargs.get('date_range', 'all'),
                'date_from': start_date.strftime('%Y-%m-%d') if start_date else None,
                'date_to': end_date.strftime('%Y-%m-%d') if end_date else None,
                'department': None,
                'employee': None,
                'project': None,
            }

            if start_date:
                domain.append(('create_date', '>=', datetime.combine(start_date, time.min)))
            if end_date:
                domain.append(('create_date', '<=', datetime.combine(end_date, time.max)))

            # Department filter
            dept_id = kwargs.get('department_id')
            dept_name = str(kwargs.get('department_name') or '').strip()
            if dept_id:
                try:
                    did = int(dept_id)
                except (TypeError, ValueError):
                    return _error(f"Invalid department_id '{dept_id}'.", status=400)
                dept_rec = request.env['hr.department'].sudo().browse(did)
                if not dept_rec.exists():
                    return _error(f"Department with id={did} not found.", status=404)
                domain += ['|', ('department_id', '=', did), ('project_id.department_id', '=', did)]
                applied_filters['department'] = {'id': dept_rec.id, 'name': dept_rec.name}
            elif dept_name:
                dept_rec = request.env['hr.department'].sudo().search([('name', '=ilike', dept_name)], limit=1)
                if not dept_rec:
                    dept_rec = request.env['hr.department'].sudo().search([('name', 'ilike', dept_name)], limit=1)
                if not dept_rec:
                    return _error(f"Department '{dept_name}' not found.", status=404)
                domain += ['|', ('department_id', '=', dept_rec.id), ('project_id.department_id', '=', dept_rec.id)]
                applied_filters['department'] = {'id': dept_rec.id, 'name': dept_rec.name}

            # Employee / Person filter
            emp_uid = None
            raw_emp_id = kwargs.get('employee_id') or kwargs.get('user_id')
            raw_emp_name = str(kwargs.get('employee_name') or kwargs.get('user_name') or '').strip()
            if raw_emp_id:
                try:
                    emp_uid = int(raw_emp_id)
                except (TypeError, ValueError):
                    return _error(f"Invalid employee_id/user_id '{raw_emp_id}'.", status=400)
                emp_user = request.env['res.users'].sudo().browse(emp_uid)
                if not emp_user.exists():
                    return _error(f"User with id={emp_uid} not found.", status=404)
                domain.append(('user_ids', 'in', [emp_uid]))
                applied_filters['employee'] = {'id': emp_user.id, 'name': emp_user.name}
            elif raw_emp_name:
                emp_user = request.env['res.users'].sudo().search([('name', '=ilike', raw_emp_name), ('share', '=', False)], limit=1)
                if not emp_user:
                    emp_user = request.env['res.users'].sudo().search([('name', 'ilike', raw_emp_name), ('share', '=', False)], limit=1)
                if not emp_user:
                    return _error(f"User '{raw_emp_name}' not found.", status=404)
                emp_uid = emp_user.id
                domain.append(('user_ids', 'in', [emp_uid]))
                applied_filters['employee'] = {'id': emp_user.id, 'name': emp_user.name}

            # Project filter
            proj_id = kwargs.get('project_id')
            proj_name = str(kwargs.get('project_name') or '').strip()
            if proj_id or proj_name:
                proj_rec, proj_err = _resolve_project_by_id_or_name(uid, project_id=proj_id, project_name=proj_name)
                if proj_err:
                    return proj_err
                domain.append(('project_id', '=', proj_rec.id))
                applied_filters['project'] = {'id': proj_rec.id, 'name': proj_rec.name}

            # Read only the fields required for the requested mode
            read_fields = ['id', 'stage_id', 'state', 'date_deadline']
            if 'is_closed' in Task._fields:
                read_fields.append('is_closed')
            if 'task_progress' in Task._fields:
                read_fields.append('task_progress')
            if want_dept or include_details:
                for opt_f in ('department_id', 'project_id', 'user_ids'):
                    if opt_f in Task._fields and opt_f not in read_fields:
                        read_fields.append(opt_f)
            if want_person and 'user_ids' in Task._fields and 'user_ids' not in read_fields:
                read_fields.append('user_ids')
            if include_details:
                for opt_f in ('name', 'priority'):
                    if opt_f in Task._fields and opt_f not in read_fields:
                        read_fields.append(opt_f)

            stage_name_map, stage_fold_map, stage_closed_map = _get_stage_maps()
            task_rows = Task.search_read(domain, read_fields, order='date_deadline asc, id desc')

            # Reference maps only loaded if breakdowns or details are requested
            user_dept_map = {}
            proj_dept_map = {}
            user_name_map = {}
            if want_dept or want_person or include_details:
                if 'hr.employee' in request.env:
                    for emp in request.env['hr.employee'].sudo().search_read(
                        [('user_id', '!=', False), ('department_id', '!=', False)],
                        ['user_id', 'department_id'],
                    ):
                        user_dept_map[emp['user_id'][0]] = emp['department_id']
                for u_rec in request.env['res.users'].sudo().search_read(
                    [('share', '=', False), ('id', '!=', 1), ('active', '=', True)],
                    ['id', 'name', 'department_id'] if 'department_id' in request.env['res.users']._fields else ['id', 'name'],
                ):
                    user_name_map[u_rec['id']] = u_rec['name']
                    if u_rec['id'] not in user_dept_map and u_rec.get('department_id'):
                        user_dept_map[u_rec['id']] = u_rec['department_id']
            if want_dept or include_details:
                if 'department_id' in request.env['project.project']._fields:
                    for pr in request.env['project.project'].sudo().search_read(
                        [('department_id', '!=', False)],
                        ['id', 'department_id'],
                    ):
                        proj_dept_map[pr['id']] = pr['department_id']

            numbers = {
                'total_tasks': 0,
                'total_pending_tasks': 0,
                'in_progress_tasks': 0,
                'not_started_tasks': 0,
                'blocked_tasks': 0,
                'overdue_tasks': 0,
                'due_today_tasks': 0,
                'completed_tasks': 0,
                'cancelled_tasks': 0,
                'completion_rate': 0.0,
            }
            dept_stats = {}
            person_stats = {}
            unassigned_pending = 0
            detail_rows = []

            for t in task_rows:
                flags = _classify_task_dict(t, stage_name_map, stage_fold_map, stage_closed_map, today_date)

                numbers['total_tasks'] += 1
                if flags['is_pending']:
                    numbers['total_pending_tasks'] += 1
                if flags['is_in_progress']:
                    numbers['in_progress_tasks'] += 1
                if flags['is_not_started']:
                    numbers['not_started_tasks'] += 1
                if flags['is_blocked']:
                    numbers['blocked_tasks'] += 1
                if flags['is_overdue']:
                    numbers['overdue_tasks'] += 1
                if flags['is_due_today']:
                    numbers['due_today_tasks'] += 1
                if flags['is_done']:
                    numbers['completed_tasks'] += 1
                if flags['is_cancelled']:
                    numbers['cancelled_tasks'] += 1

                resolved_dept_id = 0
                resolved_dept_name = 'General'
                if want_dept or include_details:
                    d_val = t.get('department_id')
                    p_val = t.get('project_id')
                    if d_val and isinstance(d_val, (list, tuple)):
                        resolved_dept_id, resolved_dept_name = d_val[0], d_val[1]
                    elif p_val and isinstance(p_val, (list, tuple)) and p_val[0] in proj_dept_map:
                        resolved_dept_id, resolved_dept_name = proj_dept_map[p_val[0]]
                    elif t.get('user_ids'):
                        for uid_item in t['user_ids']:
                            if uid_item in user_dept_map:
                                resolved_dept_id, resolved_dept_name = user_dept_map[uid_item]
                                break

                if want_dept:
                    d_bucket = dept_stats.setdefault(resolved_dept_name, {
                        'department_id': resolved_dept_id,
                        'department_name': resolved_dept_name,
                        'total_tasks': 0,
                        'pending_tasks': 0,
                        'in_progress_tasks': 0,
                        'not_started_tasks': 0,
                        'blocked_tasks': 0,
                        'overdue_tasks': 0,
                        'completed_tasks': 0,
                    })
                    _accumulate_bucket(d_bucket, flags)

                if want_person:
                    u_ids = [u for u in (t.get('user_ids') or []) if u != 1]
                    if not u_ids:
                        if flags['is_pending']:
                            unassigned_pending += 1
                    else:
                        for u_id in u_ids:
                            if emp_uid and u_id != emp_uid:
                                continue
                            u_name = user_name_map.get(u_id)
                            if not u_name:
                                continue
                            u_dept = user_dept_map.get(u_id)
                            p_bucket = person_stats.setdefault(u_id, {
                                'user_id': u_id,
                                'name': u_name,
                                'department_name': u_dept[1] if u_dept else 'General',
                                'total_tasks': 0,
                                'pending_tasks': 0,
                                'in_progress_tasks': 0,
                                'not_started_tasks': 0,
                                'blocked_tasks': 0,
                                'overdue_tasks': 0,
                                'completed_tasks': 0,
                            })
                            _accumulate_bucket(p_bucket, flags)

                if include_details and _matches_status(status_key, flags):
                    stage_val = t.get('stage_id')
                    proj_val = t.get('project_id')
                    detail_rows.append({
                        'id': t['id'],
                        'name': t.get('name') or '',
                        'project': proj_val[1] if isinstance(proj_val, (list, tuple)) else None,
                        'department': resolved_dept_name,
                        'assignees': [user_name_map.get(u, f'User#{u}') for u in (t.get('user_ids') or [])],
                        'stage': stage_val[1] if isinstance(stage_val, (list, tuple)) else None,
                        'state': t.get('state'),
                        'priority': t.get('priority'),
                        'date_deadline': str(t['date_deadline']) if t.get('date_deadline') else None,
                        'is_overdue': flags['is_overdue'],
                        'is_blocked': flags['is_blocked'],
                    })

            if numbers['total_tasks'] > 0:
                numbers['completion_rate'] = round((numbers['completed_tasks'] / numbers['total_tasks']) * 100, 1)

            mode_parts = []
            if want_dept:
                mode_parts.append('department_wise')
            if want_person:
                mode_parts.append('person_wise')
            if include_details:
                mode_parts.append('details')
            mode_name = '+'.join(mode_parts) if mode_parts else 'numbers_only'

            response_data = {
                'mode': mode_name,
                'filters': applied_filters,
                'numbers': numbers,
            }

            if want_dept:
                response_data['department_wise'] = _finalize_breakdown(dept_stats.values())

            if want_person:
                response_data['person_wise'] = _finalize_breakdown(person_stats.values())
                response_data['unassigned_pending_tasks'] = unassigned_pending

            if include_details:
                try:
                    limit = max(1, min(int(kwargs.get('limit', 50)), 200))
                    offset = max(0, int(kwargs.get('offset', 0)))
                except (TypeError, ValueError):
                    return _error("'limit' and 'offset' must be integers.", status=400)
                response_data['details'] = {
                    'status_filter': status_key,
                    'total_matching': len(detail_rows),
                    'limit': limit,
                    'offset': offset,
                    'tasks': detail_rows[offset:offset + limit],
                }

            return _success(response_data)

        except Exception as e:
            return _error(str(e), status=500)

    # -----------------------------------------------------------------------

    @http.route(['/api/analytics/user_performance', '/api/analytics/performance'], type='http', auth='public', methods=['GET'], csrf=False)
    def get_user_performance(self, **kwargs):
        """
        GET /api/analytics/user_performance
        Returns user task performance (on-time completion percentage + rating note).
        Access rules:
            - Administrators and Managers can view any user's performance (?user_id / ?user_name),
              filter by department (?department_id / ?department_name), or list all users.
            - Regular users can ONLY view their own performance (403 if requesting another user,
              a department, or all users).
        Optional filters:
            ?user_id=<int> / ?employee_id=<int>
            ?user_name=<str> / ?employee_name=<str> / ?name=<str>
            ?department_id=<int> / ?department_name=<str>   (Admin/Manager only)
            ?project_id=<int> / ?project_name=<str>
            ?date_range=all|today|7d|30d|90d|this_month|last_month|this_year
            ?date_from=YYYY-MM-DD&date_to=YYYY-MM-DD
            ?self=1                                         (get own performance even as Admin/Manager)
        """
        try:
            uid = _authenticate_api()
            curr_user = request.env['res.users'].sudo().browse(uid)
            is_admin_or_mgr = _is_admin_or_manager(curr_user)

            raw_user_id = kwargs.get('user_id') or kwargs.get('employee_id')
            raw_user_name = str(
                kwargs.get('user_name') or kwargs.get('employee_name') or kwargs.get('name') or ''
            ).strip()
            dept_id = kwargs.get('department_id')
            dept_name = str(kwargs.get('department_name') or '').strip()
            want_all = _is_true_flag(kwargs.get('all'))
            want_self = _is_true_flag(kwargs.get('self')) or _is_true_flag(kwargs.get('my'))

            if not is_admin_or_mgr:
                if want_all or dept_id or dept_name:
                    return _error(
                        "Access Denied: Regular users can only view their own performance. "
                        "Only Administrators and Managers can view department or team performance.",
                        status=403,
                    )
                if raw_user_id and str(raw_user_id).strip() != str(uid):
                    return _error(
                        "Access Denied: You can only check your own performance. "
                        "Only Administrators and Managers can view another user's performance.",
                        status=403,
                    )
                if raw_user_name:
                    curr_name = (curr_user.name or '').strip().lower()
                    if raw_user_name.lower() != curr_name and raw_user_name.lower() not in curr_name:
                        return _error(
                            "Access Denied: You can only check your own performance. "
                            "Only Administrators and Managers can view another user's performance.",
                            status=403,
                        )
                target_users = curr_user
                single_user_mode = True
            else:
                if want_self and not raw_user_id and not raw_user_name:
                    target_users = curr_user
                    single_user_mode = True
                elif raw_user_id or raw_user_name:
                    target_user, user_err = _resolve_user_by_id_or_name(
                        raw_user_id=raw_user_id,
                        raw_user_name=raw_user_name,
                    )
                    if user_err:
                        return user_err
                    target_users = target_user
                    single_user_mode = True
                else:
                    single_user_mode = False
                    user_domain = [('share', '=', False), ('active', '=', True), ('id', '!=', 1)]
                    dept_rec = None
                    if dept_id:
                        try:
                            did = int(dept_id)
                        except (TypeError, ValueError):
                            return _error(f"Invalid department_id '{dept_id}'.", status=400)
                        dept_rec = request.env['hr.department'].sudo().browse(did)
                        if not dept_rec.exists():
                            return _error(f"Department with id={did} not found.", status=404)
                    elif dept_name:
                        dept_rec = request.env['hr.department'].sudo().search([('name', '=ilike', dept_name)], limit=1)
                        if not dept_rec:
                            dept_rec = request.env['hr.department'].sudo().search([('name', 'ilike', dept_name)], limit=1)
                        if not dept_rec:
                            return _error(f"Department '{dept_name}' not found.", status=404)

                    if dept_rec:
                        dept_uids = set()
                        if 'department_id' in request.env['res.users']._fields:
                            dept_uids.update(
                                request.env['res.users'].sudo().search([
                                    ('department_id', '=', dept_rec.id),
                                    ('share', '=', False),
                                    ('active', '=', True),
                                ]).ids
                            )
                        if 'hr.employee' in request.env:
                            emp_uids = request.env['hr.employee'].sudo().search([
                                ('department_id', '=', dept_rec.id),
                                ('user_id', '!=', False),
                            ]).mapped('user_id.id')
                            dept_uids.update(emp_uids)
                        user_domain.append(('id', 'in', list(dept_uids)))

                    target_users = request.env['res.users'].sudo().search(user_domain, order='name asc')

            Task = request.env['project.task'].sudo()
            today_date = fields.Date.context_today(Task)

            start_date, end_date, date_err = _compute_date_bounds(
                kwargs.get('date_range', 'all'),
                kwargs.get('date_from'),
                kwargs.get('date_to'),
                today_date,
            )
            if date_err:
                return date_err

            task_domain = [('active', '=', True), ('user_ids', 'in', target_users.ids or [0])]
            if start_date:
                task_domain.append(('create_date', '>=', datetime.combine(start_date, time.min)))
            if end_date:
                task_domain.append(('create_date', '<=', datetime.combine(end_date, time.max)))

            applied_project = None
            proj_id = kwargs.get('project_id')
            proj_name = str(kwargs.get('project_name') or '').strip()
            if proj_id or proj_name:
                proj_rec, proj_err = _resolve_project_by_id_or_name(uid, project_id=proj_id, project_name=proj_name)
                if proj_err:
                    return proj_err
                task_domain.append(('project_id', '=', proj_rec.id))
                applied_project = {'id': proj_rec.id, 'name': proj_rec.name}

            read_fields = ['id', 'user_ids', 'state', 'stage_id', 'date_deadline', 'date_last_stage_update', 'write_date']
            if 'is_closed' in Task._fields:
                read_fields.append('is_closed')
            if 'task_progress' in Task._fields:
                read_fields.append('task_progress')

            stage_name_map, stage_fold_map, stage_closed_map = _get_stage_maps()
            task_rows = Task.search_read(task_domain, read_fields)

            user_dept_map = {}
            if 'hr.employee' in request.env:
                for emp in request.env['hr.employee'].sudo().search_read(
                    [('user_id', 'in', target_users.ids), ('department_id', '!=', False)],
                    ['user_id', 'department_id'],
                ):
                    user_dept_map[emp['user_id'][0]] = emp['department_id'][1]
            for u in target_users:
                if u.id not in user_dept_map and hasattr(u, 'department_id') and u.department_id:
                    user_dept_map[u.id] = u.department_id.name

            stats_map = {
                u.id: {
                    'user_id': u.id,
                    'name': u.name,
                    'department_name': user_dept_map.get(u.id, 'General'),
                    'total_assigned_tasks': 0,
                    'total_tasks_done': 0,
                    'on_time_tasks': 0,
                    'late_tasks': 0,
                    'pending_tasks': 0,
                    'overdue_tasks': 0,
                }
                for u in target_users
            }

            for t in task_rows:
                flags = _classify_task_dict(t, stage_name_map, stage_fold_map, stage_closed_map, today_date)
                is_done_for_perf = (t.get('state') == '1_done')
                is_on_time = True
                if is_done_for_perf:
                    dd_date = _parse_iso_date(t.get('date_deadline'))
                    comp_dt = t.get('date_last_stage_update') or t.get('write_date')
                    if comp_dt and dd_date:
                        comp_date = fields.Date.context_today(Task, comp_dt) if isinstance(comp_dt, datetime) else _parse_iso_date(comp_dt)
                        if comp_date and comp_date > dd_date:
                            is_on_time = False

                for u_id in (t.get('user_ids') or []):
                    bucket = stats_map.get(u_id)
                    if not bucket:
                        continue
                    bucket['total_assigned_tasks'] += 1
                    if flags['is_pending']:
                        bucket['pending_tasks'] += 1
                    if flags['is_overdue']:
                        bucket['overdue_tasks'] += 1
                    if is_done_for_perf:
                        bucket['total_tasks_done'] += 1
                        if is_on_time:
                            bucket['on_time_tasks'] += 1
                        else:
                            bucket['late_tasks'] += 1

            entries = []
            for bucket in stats_map.values():
                if not single_user_mode and bucket['total_assigned_tasks'] == 0 and not _is_true_flag(kwargs.get('include_empty')):
                    continue
                done_cnt = bucket['total_tasks_done']
                perf_pct = round((bucket['on_time_tasks'] / done_cnt) * 100.0, 1) if done_cnt > 0 else 0.0
                rating, note = _get_performance_assessment(perf_pct, done_cnt)
                bucket['performance_percentage'] = perf_pct
                bucket['rating'] = rating
                bucket['note'] = note
                entries.append(bucket)

            filters_meta = {
                'date_range': kwargs.get('date_range', 'all'),
                'date_from': start_date.strftime('%Y-%m-%d') if start_date else None,
                'date_to': end_date.strftime('%Y-%m-%d') if end_date else None,
                'project': applied_project,
            }

            if single_user_mode:
                return _success({
                    'mode': 'single_user',
                    'filters': filters_meta,
                    'user_performance': entries[0],
                })

            sort_order = str(kwargs.get('sort') or 'desc').strip().lower()
            entries.sort(
                key=lambda item: (item['total_tasks_done'] > 0, item['performance_percentage'], item['total_tasks_done']),
                reverse=(sort_order != 'asc'),
            )
            evaluated = [e for e in entries if e['total_tasks_done'] > 0]
            avg_perf = round(sum(e['performance_percentage'] for e in evaluated) / len(evaluated), 1) if evaluated else 0.0

            return _success({
                'mode': 'team_performance',
                'filters': filters_meta,
                'total_users': len(entries),
                'summary': {
                    'average_performance_percentage': avg_perf,
                    'excellent_count': sum(1 for e in entries if e['rating'] == 'Excellent'),
                    'good_count': sum(1 for e in entries if e['rating'] == 'Good'),
                    'average_count': sum(1 for e in entries if e['rating'] == 'Average'),
                    'poor_count': sum(1 for e in entries if e['rating'] == 'Poor'),
                    'no_data_count': sum(1 for e in entries if e['rating'] == 'No Data'),
                },
                'users': entries,
            })

        except Exception as e:
            return _error(str(e), status=500)

