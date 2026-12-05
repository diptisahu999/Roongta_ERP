# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError
from datetime import datetime, date, timedelta
import pytz
import logging

_logger = logging.getLogger(__name__)


class ProjectTaskMOM(models.Model):
    _name = 'project.task.mom'
    _description = 'Task Minutes of Meeting (MOM)'
    _order = 'date desc, id desc'

    name = fields.Char(string='Meeting Subject / Title', required=True)
    task_id = fields.Many2one('project.task', string='Primary Task', ondelete='set null', required=False)
    task_ids = fields.Many2many(
        'project.task',
        'project_task_mom_task_rel',
        'mom_id',
        'task_id',
        string='Linked Tasks',
    )
    project_id = fields.Many2one('project.project', string='Project', related='task_id.project_id', store=True, readonly=True)
    department_id = fields.Many2one('hr.department', string='Department', related='task_id.department_id', store=True, readonly=True)
    date = fields.Datetime(string='Meeting Date & Time', default=fields.Datetime.now, required=True)
    attendee_ids = fields.Many2many('res.users', string='Attendees')
    key_discussion = fields.Text(string='Key Discussion / Notes')
    decisions = fields.Text(string='Decisions Taken')
    action_items = fields.Text(string='Action Items')
    created_by = fields.Many2one('res.users', string='Created By', default=lambda self: self.env.user)

    def init(self):
        super().init()
        self.env.cr.execute("""
            INSERT INTO project_task_mom_task_rel (mom_id, task_id)
            SELECT m.id, m.task_id
            FROM project_task_mom m
            WHERE m.task_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM project_task_mom_task_rel r
                  WHERE r.mom_id = m.id AND r.task_id = m.task_id
              )
        """)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            if rec.task_ids and not rec.task_id:
                rec.with_context(_syncing_mom_tasks=True).write({'task_id': rec.task_ids[0].id})
            elif rec.task_id and rec.task_id not in rec.task_ids:
                rec.with_context(_syncing_mom_tasks=True).write({'task_ids': [(4, rec.task_id.id)]})
        return records

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get('_syncing_mom_tasks'):
            if 'task_ids' in vals and 'task_id' not in vals:
                for rec in self:
                    first_task = rec.task_ids[:1]
                    if rec.task_id != first_task:
                        rec.with_context(_syncing_mom_tasks=True).write({'task_id': first_task.id if first_task else False})
            elif 'task_id' in vals and 'task_ids' not in vals:
                for rec in self:
                    if rec.task_id and rec.task_id not in rec.task_ids:
                        rec.with_context(_syncing_mom_tasks=True).write({'task_ids': [(4, rec.task_id.id)]})
        return res


class ProjectTaskBlocker(models.Model):
    _name = 'project.task.blocker'
    _description = 'Task Blocker / Impediment'
    _order = 'status asc, severity desc, id desc'

    name = fields.Char(string='Blocker Description / Root Cause', required=True)
    task_id = fields.Many2one('project.task', string='Task', ondelete='cascade', required=True)
    project_id = fields.Many2one('project.project', string='Project', related='task_id.project_id', store=True, readonly=True)
    department_id = fields.Many2one('hr.department', string='Department', related='task_id.department_id', store=True, readonly=True)
    category = fields.Selection([
        ('internal', 'Internal Dependency'),
        ('external', 'External / Client Dependency'),
        ('management', 'Management Decision / Approval'),
        ('technical', 'Technical / Infrastructure'),
        ('other', 'Other'),
    ], string='Category', default='internal', required=True)
    severity = fields.Selection([
        ('critical', 'Critical (Blocks Work)'),
        ('moderate', 'Moderate (Slows Down)'),
        ('low', 'Low (Minor)'),
    ], string='Severity', default='critical', required=True)
    status = fields.Selection([
        ('active', 'Active Blocker'),
        ('resolved', 'Resolved'),
    ], string='Status', default='active', required=True)
    date_blocked = fields.Date(string='Date Blocked', default=fields.Date.context_today, required=True)
    date_resolved = fields.Date(string='Date Resolved')
    assigned_to = fields.Many2one('res.users', string='Assigned to Resolve')
    resolution_notes = fields.Text(string='Resolution Notes')
    created_by = fields.Many2one('res.users', string='Reported By', default=lambda self: self.env.user)


class ProjectTask(models.Model):
    _inherit = 'project.task'

    mom_ids = fields.Many2many(
        'project.task.mom',
        'project_task_mom_task_rel',
        'task_id',
        'mom_id',
        string='Minutes of Meeting',
    )
    mom_count = fields.Integer(string='MOM Count', compute='_compute_mom_blocker_counts', store=False)

    blocker_ids = fields.One2many('project.task.blocker', 'task_id', string='Blockers')
    active_blocker_count = fields.Integer(string='Active Blockers', compute='_compute_mom_blocker_counts', store=False)

    @api.depends('mom_ids', 'blocker_ids.status')
    def _compute_mom_blocker_counts(self):
        for task in self:
            task.mom_count = len(task.mom_ids)
            task.active_blocker_count = len(task.blocker_ids.filtered(lambda b: b.status == 'active'))

    def action_view_task_moms(self):
        self.ensure_one()
        return {
            'name': f'MOMs - {self.name}',
            'type': 'ir.actions.act_window',
            'res_model': 'project.task.mom',
            'view_mode': 'list,form',
            'domain': ['|', ('task_ids', 'in', [self.id]), ('task_id', '=', self.id)],
            'context': {
                'default_task_id': self.id,
                'default_task_ids': [(6, 0, [self.id])],
            },
        }

    def action_view_task_blockers(self):
        self.ensure_one()
        return {
            'name': f'Blockers - {self.name}',
            'type': 'ir.actions.act_window',
            'res_model': 'project.task.blocker',
            'view_mode': 'list,form',
            'domain': [('task_id', '=', self.id)],
            'context': {
                'default_task_id': self.id,
            },
        }

    @api.model
    def _get_accessible_task_domain(self):
        """Return base task domain scoped by the current user's role."""
        uid = self.env.uid
        is_admin = bool(
            self.env.su or
            self.env.user.has_group('base.group_system') or
            self.env.user.has_group('project.group_project_manager')
        )
        is_manager = self.env.user.has_group('custom_project.group_project_manager_custom')

        task_domain = [('active', '=', True)]
        managed_project_ids = []
        if not is_admin:
            if is_manager:
                managed_project_ids = self.env['project.project'].sudo().search([
                    '|',
                    ('user_id', '=', uid),
                    ('assigned_user_ids', 'in', [uid]),
                ]).ids
                task_domain.extend([
                    '|', '|',
                    ('user_ids', 'in', [uid]),
                    ('create_uid', '=', uid),
                    ('project_id', 'in', managed_project_ids),
                ])
            else:
                task_domain.extend([
                    '|',
                    ('user_ids', 'in', [uid]),
                    ('create_uid', '=', uid),
                ])
        return task_domain, is_admin, is_manager, managed_project_ids

    @api.model
    def _format_tasks_simple(self, tasks):
        """Format task records with project info for modal dropdown grouping."""
        return [
            {
                'id': t.id,
                'name': f"#{t.id} - {t.name}",
                'title': t.name or '',
                'project_id': t.project_id.id if t.project_id else False,
                'project_name': t.project_id.name if t.project_id else 'No Project',
            }
            for t in tasks
        ]

    @api.model
    def search_modal_tasks(self, project_id=None, search_term='', limit=300):
        """Search accessible tasks filtered by project and search term for MOM/Blocker modals."""
        task_domain, _, _, _ = self._get_accessible_task_domain()

        if project_id and project_id != 'all':
            if project_id == 'none':
                task_domain.append(('project_id', '=', False))
            else:
                try:
                    task_domain.append(('project_id', '=', int(project_id)))
                except (ValueError, TypeError):
                    pass

        term = (search_term or '').strip()
        if term:
            clean_id = term[1:].strip() if term.startswith('#') else term
            if clean_id.isdigit():
                task_domain.extend([
                    '|', '|',
                    ('id', '=', int(clean_id)),
                    ('name', 'ilike', term),
                    ('project_id.name', 'ilike', term),
                ])
            else:
                task_domain.extend([
                    '|',
                    ('name', 'ilike', term),
                    ('project_id.name', 'ilike', term),
                ])

        tasks = self.search(
            task_domain,
            order='project_id asc, date_deadline asc, create_date desc',
            limit=min(max(int(limit or 300), 1), 500),
        )
        return self._format_tasks_simple(tasks)

    @api.model
    def quick_create_modal_task(self, vals):
        """Create a new project.task from the MOM/Blocker modal and return its formatted summary."""
        vals = dict(vals or {})
        name = (vals.get('name') or '').strip()
        if not name:
            raise UserError(_("Please enter a task title."))

        project_id = vals.get('project_id')
        proj_rec = False
        if project_id and project_id not in ('all', 'none', 'false', False):
            try:
                proj_rec = self.env['project.project'].browse(int(project_id))
                if not proj_rec.exists():
                    proj_rec = False
            except (ValueError, TypeError):
                proj_rec = False

        dept_id = vals.get('department_id')
        if dept_id:
            try:
                dept_id = int(dept_id)
            except (ValueError, TypeError):
                dept_id = False
        elif proj_rec and getattr(proj_rec, 'department_id', False):
            dept_id = proj_rec.department_id.id

        deadline = vals.get('date_deadline') or fields.Date.to_string(
            fields.Date.context_today(self) + timedelta(days=3)
        )

        assignee_id = vals.get('user_id')
        if assignee_id:
            try:
                user_ids = [(6, 0, [int(assignee_id)])]
            except (ValueError, TypeError):
                user_ids = [(6, 0, [self.env.uid])]
        else:
            user_ids = [(6, 0, [self.env.uid])]

        create_vals = {
            'name': name,
            'project_id': proj_rec.id if proj_rec else False,
            'date_deadline': deadline,
            'user_ids': user_ids,
        }
        if dept_id:
            create_vals['department_id'] = dept_id

        task = self.create(create_vals)
        return self._format_tasks_simple(task)[0]

    @api.model
    def get_task_tracking_dashboard_data(self, filters=None):
        """Fetch unified data for the 3 Dedicated Tiles: MOM, Blockers, and Timeline."""
        if filters is None:
            filters = {}

        today = fields.Date.context_today(self)
        uid = self.env.uid

        # Timezone setup
        user_tz_name = self.env.user.tz or 'Asia/Kolkata'
        try:
            user_tz = pytz.timezone(user_tz_name)
        except Exception:
            user_tz = pytz.timezone('Asia/Kolkata')

        # Base role scoping
        task_domain, is_admin, is_manager, managed_project_ids = self._get_accessible_task_domain()

        # Filter: Department
        dept_filter = filters.get('department_id')
        if dept_filter and dept_filter != 'all':
            try:
                task_domain.append(('department_id', '=', int(dept_filter)))
            except (ValueError, TypeError):
                pass

        # Filter: Project
        proj_filter = filters.get('project_id')
        if proj_filter and proj_filter != 'all':
            try:
                task_domain.append(('project_id', '=', int(proj_filter)))
            except (ValueError, TypeError):
                pass

        # Filter: Search term
        search_term = filters.get('search_term', '').strip()
        if search_term:
            task_domain.append(('name', 'ilike', search_term))

        tasks = self.search(task_domain, order='date_deadline asc, create_date desc', limit=200)

        # Base role scoping for MOMs and Blockers
        base_sub_domain = []
        if not is_admin:
            if is_manager and managed_project_ids:
                base_sub_domain.extend(['|', '|', ('task_id.user_ids', 'in', [uid]), ('task_id.create_uid', '=', uid), ('project_id', 'in', managed_project_ids)])
            else:
                base_sub_domain.extend(['|', ('task_id.user_ids', 'in', [uid]), ('task_id.create_uid', '=', uid)])

        # ═══ 1. TILE 1: MOM (Minutes of Meeting) ═══
        mom_domain = []
        if not is_admin:
            if is_manager and managed_project_ids:
                mom_domain.extend([
                    '|', '|', '|',
                    ('task_ids.user_ids', 'in', [uid]),
                    ('task_ids.create_uid', '=', uid),
                    ('task_ids.project_id', 'in', managed_project_ids),
                    ('project_id', 'in', managed_project_ids),
                ])
            else:
                mom_domain.extend([
                    '|', '|',
                    ('task_ids.user_ids', 'in', [uid]),
                    ('task_ids.create_uid', '=', uid),
                    ('task_id.user_ids', 'in', [uid]),
                ])
        if dept_filter and dept_filter != 'all':
            try:
                did = int(dept_filter)
                mom_domain.extend(['|', ('task_ids.department_id', '=', did), ('department_id', '=', did)])
            except (ValueError, TypeError):
                pass
        if proj_filter and proj_filter != 'all':
            try:
                pid = int(proj_filter)
                mom_domain.extend(['|', ('task_ids.project_id', '=', pid), ('project_id', '=', pid)])
            except (ValueError, TypeError):
                pass
        if search_term:
            mom_domain.extend(['|', '|', ('name', 'ilike', search_term), ('task_ids.name', 'ilike', search_term), ('task_id.name', 'ilike', search_term)])

        moms = self.env['project.task.mom'].search(mom_domain, order='date desc', limit=50)
        mom_list = []
        for m in moms:
            dt_formatted = ""
            dt_iso = ""
            if m.date:
                utc_dt = pytz.utc.localize(m.date) if m.date.tzinfo is None else m.date
                local_dt = utc_dt.astimezone(user_tz)
                dt_formatted = local_dt.strftime('%d %b %Y, %I:%M %p')
                dt_iso = local_dt.strftime('%Y-%m-%dT%H:%M')

            linked_tasks = m.task_ids or m.task_id
            tasks_payload = self._format_tasks_simple(linked_tasks)
            proj_names = []
            dept_names = []
            for t in linked_tasks:
                pn = t.project_id.name if t.project_id else 'General'
                dn = t.department_id.name if t.department_id else 'General'
                if pn not in proj_names:
                    proj_names.append(pn)
                if dn not in dept_names:
                    dept_names.append(dn)

            attendees = [{'id': u.id, 'name': u.name} for u in m.attendee_ids]
            mom_list.append({
                'id': m.id,
                'name': m.name,
                'task_id': linked_tasks[0].id if linked_tasks else False,
                'task_name': linked_tasks[0].name if linked_tasks else '',
                'task_ids': linked_tasks.ids,
                'tasks': tasks_payload,
                'project_name': ', '.join(proj_names) if proj_names else (m.project_id.name or 'General'),
                'dept_name': ', '.join(dept_names) if dept_names else (m.department_id.name or 'General'),
                'date': dt_formatted,
                'date_iso': dt_iso,
                'attendees': attendees,
                'key_discussion': m.key_discussion or '',
                'decisions': m.decisions or '',
                'action_items': m.action_items or '',
                'created_by': m.created_by.name if m.created_by else 'User',
            })

        # ═══ 2. TILE 2: BLOCKERS ═══
        blocker_domain = list(base_sub_domain)
        if dept_filter and dept_filter != 'all':
            try:
                blocker_domain.append(('department_id', '=', int(dept_filter)))
            except (ValueError, TypeError):
                pass
        if proj_filter and proj_filter != 'all':
            try:
                blocker_domain.append(('project_id', '=', int(proj_filter)))
            except (ValueError, TypeError):
                pass
        if search_term:
            blocker_domain.extend(['|', ('name', 'ilike', search_term), ('task_id.name', 'ilike', search_term)])

        blockers = self.env['project.task.blocker'].search(blocker_domain, order='status asc, severity desc, id desc', limit=50)
        blocker_list = []
        active_blocker_count = 0
        critical_blocker_count = 0

        for b in blockers:
            if b.status == 'active':
                active_blocker_count += 1
                if b.severity == 'critical':
                    critical_blocker_count += 1

            days_blocked = (today - b.date_blocked).days if b.date_blocked else 0
            blocker_list.append({
                'id': b.id,
                'name': b.name,
                'task_id': b.task_id.id,
                'task_name': b.task_id.name,
                'project_name': b.project_id.name or 'General',
                'dept_name': b.department_id.name or 'General',
                'category': b.category,
                'category_label': dict(b._fields['category'].selection).get(b.category, b.category),
                'severity': b.severity,
                'severity_label': dict(b._fields['severity'].selection).get(b.severity, b.severity),
                'status': b.status,
                'date_blocked': b.date_blocked.strftime('%d %b %Y') if b.date_blocked else '',
                'date_resolved': b.date_resolved.strftime('%d %b %Y') if b.date_resolved else '',
                'days_blocked': max(0, days_blocked),
                'assigned_to_name': b.assigned_to.name if b.assigned_to else 'Unassigned',
                'resolution_notes': b.resolution_notes or '',
                'reported_by': b.created_by.name if b.created_by else 'User',
            })

        # ═══ 3. TILE 3: TIMELINE ═══
        total_tracked_tasks = 0
        try:
            total_tracked_tasks = self.search_count(task_domain)
        except Exception:
            total_tracked_tasks = len(tasks)

        # Accurately compute total overdue count across the full task domain
        total_overdue_tasks = 0
        try:
            done_stages = self.env['project.task.type'].sudo().search([
                '|',
                ('fold', '=', True),
                ('name', 'ilike', 'done'),
            ]).ids
            overdue_domain = list(task_domain) + [
                ('date_deadline', '<', today),
                ('state', 'not in', ['1_done', '1_canceled']),
            ]
            if done_stages:
                overdue_domain.append(('stage_id', 'not in', done_stages))
            total_overdue_tasks = self.search_count(overdue_domain)
        except Exception:
            total_overdue_tasks = 0

        timeline_list = []
        overdue_in_list = 0

        for t in tasks:
            st_name = (t.stage_id.name or '').strip().lower() if t.stage_id else ''
            is_done = (
                t.state == '1_done' or
                bool(getattr(t, 'is_closed', False) and t.state not in ['1_canceled', '01_in_progress']) or
                st_name in ['done', 'completed', 'task completed', 'task complete', 'work done', 'pass', "md's approval done"] or
                (any(w in st_name for w in ['complete', 'done', 'closed', 'finished']) and not any(w in st_name for w in ['pending', 'cancel', 'fail', 'hold'])) or
                bool(t.stage_id and t.stage_id.fold and not any(w in st_name for w in ['cancel', 'fail', 'hold', 'pending'])) or
                ((t.task_progress_rate or 0) >= 100)
            )
            dd_val = t.date_deadline
            is_overdue = False
            days_left = None
            formatted_dd = ""

            if dd_val:
                formatted_dd = dd_val.strftime('%d %b %Y')
                if not is_done and dd_val < today:
                    is_overdue = True
                    overdue_in_list += 1
                    days_left = (today - dd_val).days  # Days overdue
                elif not is_done:
                    days_left = (dd_val - today).days  # Days remaining

            prog = t.task_progress_rate or 0.0
            if not prog and hasattr(t, 'task_progress') and t.task_progress:
                try:
                    prog = float(t.task_progress)
                except Exception:
                    prog = 0.0

            create_dt_fmt = ""
            if t.create_date:
                utc_dt = pytz.utc.localize(t.create_date) if t.create_date.tzinfo is None else t.create_date
                create_dt_fmt = utc_dt.astimezone(user_tz).strftime('%d %b %Y')

            timeline_list.append({
                'id': t.id,
                'name': t.name,
                'project_name': t.project_id.name if t.project_id else 'General',
                'dept_name': t.department_id.name if t.department_id else 'General',
                'stage_name': t.stage_id.name if t.stage_id else (t.state or 'To Do'),
                'progress': int(round(prog)),
                'is_done': is_done,
                'is_overdue': is_overdue,
                'days_left': days_left,
                'create_date': create_dt_fmt,
                'deadline': formatted_dd,
                'days_open': max(0, (today - t.create_date.date()).days) if t.create_date else 0,
                'assignees': [{'id': u.id, 'name': u.name} for u in t.user_ids],
                'has_active_blocker': bool(t.blocker_ids.filtered(lambda b: b.status == 'active')),
            })

        if total_overdue_tasks == 0 and overdue_in_list > 0:
            total_overdue_tasks = overdue_in_list
        if total_tracked_tasks == 0 and len(timeline_list) > 0:
            total_tracked_tasks = len(timeline_list)

        # Filter lists for dropdowns
        all_depts = self.env['hr.department'].search_read([], ['id', 'name'], order='name asc')
        if is_admin:
            all_projs = self.env['project.project'].search_read([('active', '=', True)], ['id', 'name', 'department_id'], order='name asc')
        elif is_manager and managed_project_ids:
            all_projs = self.env['project.project'].sudo().search_read([('id', 'in', managed_project_ids), ('active', '=', True)], ['id', 'name', 'department_id'], order='name asc')
        else:
            all_projs = self.env['project.project'].search_read([('active', '=', True)], ['id', 'name', 'department_id'], order='name asc')

        for p in all_projs:
            dep = p.get('department_id')
            p['department_id'] = dep[0] if isinstance(dep, (list, tuple)) and dep else False

        all_users = self.env['res.users'].search_read([('share', '=', False)], ['id', 'name'], order='name asc')

        return {
            'metrics': {
                'total_moms': len(mom_list),
                'active_blockers': active_blocker_count,
                'critical_blockers': critical_blocker_count,
                'tracked_tasks': total_tracked_tasks,
                'overdue_timelines': total_overdue_tasks,
            },
            'moms': mom_list,
            'blockers': blocker_list,
            'timelines': timeline_list,
            'departments': all_depts,
            'projects': all_projs,
            'users': all_users,
            'current_user_id': uid,
            'tasks_simple': self._format_tasks_simple(tasks[:100]),
        }

    @api.model
    def _prepare_mom_vals(self, vals):
        """Normalize MOM payload values including converting local datetime to UTC."""
        prepared = dict(vals or {})
        date_val = prepared.get('date')
        if date_val:
            user_tz_name = self.env.user.tz or 'Asia/Kolkata'
            try:
                user_tz = pytz.timezone(user_tz_name)
            except Exception:
                user_tz = pytz.timezone('Asia/Kolkata')
            dt_str = str(date_val).strip().replace('T', ' ')
            if len(dt_str) == 16:
                dt_str += ':00'
            try:
                naive_dt = datetime.strptime(dt_str[:19], '%Y-%m-%d %H:%M:%S')
                utc_dt = user_tz.localize(naive_dt).astimezone(pytz.utc).replace(tzinfo=None)
                prepared['date'] = fields.Datetime.to_string(utc_dt)
            except Exception:
                prepared['date'] = dt_str

        raw_task_ids = prepared.get('task_ids')
        if isinstance(raw_task_ids, list) and raw_task_ids and isinstance(raw_task_ids[0], int):
            prepared['task_ids'] = [(6, 0, raw_task_ids)]
            if not prepared.get('task_id'):
                prepared['task_id'] = raw_task_ids[0]
        elif isinstance(raw_task_ids, list) and raw_task_ids and isinstance(raw_task_ids[0], (list, tuple)):
            for cmd in raw_task_ids:
                if len(cmd) >= 3 and cmd[0] == 6:
                    if cmd[2] and not prepared.get('task_id'):
                        prepared['task_id'] = cmd[2][0]
                    elif not cmd[2]:
                        prepared['task_id'] = False
                    break
        elif prepared.get('task_id') and 'task_ids' not in prepared:
            prepared['task_ids'] = [(6, 0, [int(prepared['task_id'])])]

        return prepared

    @api.model
    def create_task_mom(self, vals):
        """Create a new Minutes of Meeting record."""
        return self.env['project.task.mom'].create(self._prepare_mom_vals(vals)).id

    @api.model
    def update_task_mom(self, mom_id, vals):
        """Update an existing Minutes of Meeting record."""
        mom = self.env['project.task.mom'].browse(int(mom_id))
        if not mom.exists():
            raise UserError(_("Minutes of Meeting record not found."))
        mom.write(self._prepare_mom_vals(vals))
        return True

    @api.model
    def create_task_blocker(self, vals):
        """Report a new blocker on a task."""
        return self.env['project.task.blocker'].create(vals).id

    @api.model
    def resolve_task_blocker(self, blocker_id, resolution_notes=''):
        """Mark a blocker as resolved."""
        blocker = self.env['project.task.blocker'].browse(int(blocker_id))
        if blocker.exists():
            blocker.write({
                'status': 'resolved',
                'date_resolved': fields.Date.context_today(self),
                'resolution_notes': resolution_notes,
            })
            return True
        return False

    @api.model
    def delete_task_mom(self, mom_id):
        """Delete a Minutes of Meeting (MOM) record."""
        mom = self.env['project.task.mom'].browse(int(mom_id))
        if mom.exists():
            mom.unlink()
            return True
        return False

    @api.model
    def delete_task_blocker(self, blocker_id):
        """Delete a Blocker record."""
        blocker = self.env['project.task.blocker'].browse(int(blocker_id))
        if blocker.exists():
            blocker.unlink()
            return True
        return False
