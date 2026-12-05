from odoo import models, fields, api, _
from odoo.exceptions import ValidationError, UserError
from datetime import datetime, date, time, timedelta
from dateutil.relativedelta import relativedelta
import calendar
import pytz
import logging

_logger = logging.getLogger(__name__)



class ProjectTask(models.Model):
    _inherit = 'project.task'

    last_user_update_date = fields.Datetime(
        string="Last Updated On",
        default=fields.Datetime.now,
        copy=False,
        tracking=True,
        index=True,
    )
    label_id = fields.Many2one('project.task.label', string='Labels', tracking=True)
    date_deadline = fields.Date(default=lambda self: fields.Date.context_today(self) + timedelta(days=3), required=True, tracking=True)
    is_deadline_readonly = fields.Boolean(compute='_compute_is_deadline_readonly')
    department_id = fields.Many2one('hr.department', string='Department', tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        now = fields.Datetime.now()
        for vals in vals_list:
            if not vals.get('last_user_update_date'):
                vals['last_user_update_date'] = now
        return super(ProjectTask, self).create(vals_list)

    def write(self, vals):
        if not self.env.context.get('install_mode') and not self.env.context.get('skip_last_user_update'):
            ignore_fields = {'last_user_update_date', 'message_follower_ids', 'activity_ids', 'access_token', 'days_open'}
            changed_keys = set(vals.keys()) - ignore_fields
            if changed_keys and 'last_user_update_date' not in vals:
                vals['last_user_update_date'] = fields.Datetime.now()
        return super(ProjectTask, self).write(vals)

    @api.model
    def _init_last_user_update_dates(self):
        """Backfill last_user_update_date from mail_message audit trail, date_last_stage_update, or create_date."""
        try:
            self.env.cr.execute("""
                UPDATE project_task pt
                SET last_user_update_date = COALESCE(
                    (
                        SELECT max(m.date) 
                        FROM mail_message m 
                        WHERE m.model = 'project.task' 
                          AND m.res_id = pt.id 
                          AND m.message_type IN ('notification', 'comment', 'user_notification')
                    ),
                    pt.date_last_stage_update,
                    pt.create_date,
                    pt.write_date
                );
            """)
        except Exception as e:
            _logger.warning("Could not backfill last_user_update_date: %s", e)

    @api.model
    def default_get(self, fields_list):
        defaults = super(ProjectTask, self).default_get(fields_list)
        project_id = defaults.get('project_id') or self.env.context.get('default_project_id')
        
        # Ensure department_id is auto-selected from project, user, or employee
        if 'department_id' in fields_list and not defaults.get('department_id'):
            dept_id = None
            if project_id:
                project = self.env['project.project'].browse(project_id)
                if project.exists() and project.department_id:
                    dept_id = project.department_id.id
            if not dept_id and hasattr(self.env.user, 'department_id') and self.env.user.department_id:
                dept_id = self.env.user.department_id.id
            if not dept_id:
                employee = self.env['hr.employee'].sudo().search([('user_id', '=', self.env.uid)], limit=1)
                if employee and employee.department_id:
                    dept_id = employee.department_id.id
            if dept_id:
                defaults['department_id'] = dept_id

        if project_id:
            project = self.env['project.project'].browse(project_id)
            if project.exists():
                if 'single_tag_id' in fields_list and not defaults.get('single_tag_id') and project.single_tag_id:
                    defaults['single_tag_id'] = project.single_tag_id.id
                if 'tag_ids' in fields_list and not defaults.get('tag_ids') and project.tag_ids:
                    defaults['tag_ids'] = [(6, 0, project.tag_ids.ids)]
        else:
            if ('single_tag_id' in fields_list or 'tag_ids' in fields_list) and not defaults.get('single_tag_id'):
                last_task = self.env['project.task'].search([
                    ('create_uid', '=', self.env.uid), 
                    ('single_tag_id', '!=', False)
                ], order='create_date desc', limit=1)
                if last_task:
                    if 'single_tag_id' in fields_list:
                        defaults['single_tag_id'] = last_task.single_tag_id.id
                    if 'tag_ids' in fields_list:
                        defaults['tag_ids'] = [(6, 0, [last_task.single_tag_id.id])]
        return defaults

    @api.onchange('project_id')
    def _onchange_project_id_department(self):
        if self.project_id and self.project_id.department_id:
            self.department_id = self.project_id.department_id
        elif not self.department_id:
            if hasattr(self.env.user, 'department_id') and self.env.user.department_id:
                self.department_id = self.env.user.department_id
            else:
                emp = self.env['hr.employee'].sudo().search([('user_id', '=', self.env.uid)], limit=1)
                if emp and emp.department_id:
                    self.department_id = emp.department_id

    @api.depends('create_date')
    def _compute_is_deadline_readonly(self):
        for task in self:
            if not task.create_date:
                task.is_deadline_readonly = False
            else:
                task.is_deadline_readonly = not self.env.user.has_group('custom_project.group_edit_task_deadline')
    priority = fields.Selection([
        ('0', 'Low'),
        ('1', 'Medium'),
        ('2', 'High'),
        ('3', 'Urgent'),
    ], default='0', string="Priority", tracking=True)
    timesheet_total = fields.Float(string='Timesheets', compute='_compute_timesheet_total')
    recurrence_time = fields.Float(string="Recurring Time", tracking=True)
    repeat_type = fields.Selection(
        selection_add=[('after', 'After')],
        ondelete={'after': 'set default'},
    )
    repeat_number = fields.Integer(
        string='Number of Repetitions',
        default=1,
        compute='_compute_repeat',
        compute_sudo=True,
        readonly=False,
    )
    repeat_weekdays = fields.Char(
        string='Repeat Weekdays',
        compute='_compute_repeat',
        compute_sudo=True,
        readonly=False,
    )
    repeat_month_day = fields.Integer(
        string='Day of Month',
        default=1,
        compute='_compute_repeat',
        compute_sudo=True,
        readonly=False,
    )
    days_open = fields.Integer(string="Days Open", compute="_compute_days_open", search="_search_days_open")
    state = fields.Selection(
        selection_add=[
            ('05_management_discussion', 'MGMT Discussion'),
        ],
        ondelete={'05_management_discussion': 'cascade'}
    )

    task_progress = fields.Selection([
        ('0', '0%'),
        ('10', '10%'),
        ('20', '20%'),
        ('30', '30%'),
        ('40', '40%'),
        ('50', '50%'),
        ('60', '60%'),
        ('70', '70%'),
        ('80', '80%'),
        ('90', '90%'),
        ('100', '100%'),
    ], string="Progress Dropdown", default='0', tracking=True, copy=False)
    task_progress_rate = fields.Float(string="Progress Rate", compute='_compute_task_progress_rate', store=True, group_operator=False, copy=False)
    progress = fields.Float(string="Progress", compute='_compute_task_progress_rate', store=True, group_operator=False, copy=False)

    @api.onchange('state', 'stage_id')
    def _onchange_state_auto_fill_progress(self):
        st_name = (self.stage_id.name or '').lower() if self.stage_id else ''
        is_done_flag = (
            self.state == '1_done' or
            (self.stage_id and (self.stage_id.fold or getattr(self.stage_id, 'is_closed', False)))
        )
        if is_done_flag:
            self.task_progress = '100'
        elif self.task_progress == '100':
            self.task_progress = '0'
            # NOTE: Do NOT force self.state = '1_done' here.
            # The user controls the state; we only auto-fill the progress percentage.

    @api.depends('task_progress', 'state', 'stage_id', 'stage_id.fold', 'stage_id.name')
    def _compute_task_progress_rate(self):
        for task in self:
            st_name = (task.stage_id.name or '').lower() if task.stage_id else ''
            is_done_flag = (
                task.state == '1_done' or
                (task.stage_id and (task.stage_id.fold or getattr(task.stage_id, 'is_closed', False)))
            )
            if is_done_flag:
                val = 100.0
                # NOTE: Do NOT write task.task_progress or task.state here.
                # A @api.depends compute method must only set its own declared
                # output fields (task_progress_rate, progress). Writing other
                # fields here causes unwanted automatic state changes.
            else:
                try:
                    raw_val = float(task.task_progress or '0')
                    val = raw_val
                except (ValueError, TypeError):
                    val = 0.0
            task.task_progress_rate = val
            task.progress = val

    @api.constrains('tag_ids')
    def _check_tag_ids_limit(self):
        for rec in self:
            if len(rec.tag_ids) > 1:
                raise ValidationError("You can only select one tag.")

    single_tag_id = fields.Many2one(
        'project.tags',
        string="Tag",
        compute='_compute_single_tag_id',
        inverse='_inverse_single_tag_id',
        store=True,
        tracking=True
    )

    @api.depends('tag_ids')
    def _compute_single_tag_id(self):
        for rec in self:
            rec.single_tag_id = rec.tag_ids[0] if rec.tag_ids else False

    def _inverse_single_tag_id(self):
        for rec in self:
            if rec.single_tag_id:
                rec.tag_ids = [(6, 0, [rec.single_tag_id.id])]
            else:
                rec.tag_ids = [(5, 0, 0)]

    @api.depends('create_date', 'state', 'date_last_stage_update')
    def _compute_days_open(self):
        for task in self:
            if not task.create_date:
                task.days_open = 0
                continue
                
            if task.state in ['1_done', '1_canceled'] and task.date_last_stage_update:
                end_date = task.date_last_stage_update.date()
            else:
                end_date = fields.Date.today()
                
            task.days_open = (end_date - task.create_date.date()).days

    def _search_days_open(self, operator, value):
        # Fetch active or all tasks since dataset is small, compute days_open, and filter
        tasks = self.search([])
        matched_ids = []
        try:
            val_int = int(value)
        except (ValueError, TypeError):
            return []
            
        for task in tasks:
            if operator == '=' and task.days_open == val_int:
                matched_ids.append(task.id)
            elif operator == '!=' and task.days_open != val_int:
                matched_ids.append(task.id)
            elif operator == '>' and task.days_open > val_int:
                matched_ids.append(task.id)
            elif operator == '>=' and task.days_open >= val_int:
                matched_ids.append(task.id)
            elif operator == '<' and task.days_open < val_int:
                matched_ids.append(task.id)
            elif operator == '<=' and task.days_open <= val_int:
                matched_ids.append(task.id)
        return [('id', 'in', matched_ids)]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            stage_id = vals.get('stage_id')
            stage_obj = self.env['project.task.type'].browse(stage_id) if stage_id else None
            st_name = (stage_obj.name or '').lower() if stage_obj else ''
            is_done_flag = (
                vals.get('state') == '1_done' or
                (stage_obj and (stage_obj.fold or getattr(stage_obj, 'is_closed', False)))
            )
            if is_done_flag:
                vals['task_progress'] = '100'
                vals['state'] = '1_done'
            # Auto-fill department and tag for sub-tasks from parent task
            parent_id = vals.get('parent_id') or self.env.context.get('default_parent_id')
            if parent_id:
                parent_task = self.env['project.task'].browse(parent_id)
                if parent_task.exists():
                    if not vals.get('department_id') and parent_task.department_id:
                        vals['department_id'] = parent_task.department_id.id
                    if not vals.get('tag_ids') and parent_task.tag_ids:
                        vals['tag_ids'] = [(6, 0, parent_task.tag_ids.ids)]
                    if not vals.get('single_tag_id') and parent_task.single_tag_id:
                        vals['single_tag_id'] = parent_task.single_tag_id.id

        if self.env.context.get('default_project_id'):
            for vals in vals_list:
                if not vals.get('department_id'):
                    raise ValidationError("Department is strictly required when adding a new task.")
                if 'date_deadline' in vals and not vals.get('date_deadline'):
                    raise ValidationError("Deadline is strictly required when adding a new task.")
                
                user_ids = vals.get('user_ids')
                has_users = False
                if user_ids:
                    for command in user_ids:
                        if command[0] == 6 and command[2]:
                            has_users = True
                        elif command[0] == 4:
                            has_users = True
                
                if not has_users:
                    raise ValidationError("Assignees are strictly required when adding a new task.")
                    
        tasks = super().create(vals_list)
        for task in tasks:
            if task.parent_id and task.user_ids:
                new_users = task.user_ids - task.parent_id.user_ids
                if new_users:
                    task.parent_id.sudo().write({
                        'user_ids': [(4, user.id) for user in new_users]
                    })
        if not self.env.context.get('skip_recurrence_schedule'):
            for task in tasks:
                if task.recurring_task and task.recurrence_id and not task.parent_id:
                    tz_name = self.env.user.tz or self.env.context.get('tz')
                    if tz_name and not task.recurrence_id.recurrence_tz:
                        task.recurrence_id.sudo().recurrence_tz = tz_name
                    task.recurrence_id.sudo()._schedule_next_occurrence(task, from_user_save=True)
        return tasks

    @api.model
    def _get_recurrence_fields(self):
        return super()._get_recurrence_fields() + ['repeat_number', 'repeat_weekdays', 'repeat_month_day']

    def _inverse_state(self):
        # Do NOT create next recurrence when marking a task as Done.
        # Recurring tasks are generated automatically on schedule via cron,
        # whether the existing task is completed or not.
        return

    @api.model
    def _read_group_stage_ids(self, *args, **kwargs):
        stages_rs = super()._read_group_stage_ids(*args, **kwargs)
        done_stages = stages_rs.filtered(lambda s: s.name and s.name.lower() == 'done')
        if done_stages:
            other_stages = stages_rs - done_stages
            return other_stages + done_stages
        return stages_rs

    @api.depends('timesheet_ids.unit_amount')
    def _compute_timesheet_total(self):
        for rec in self:
            rec.timesheet_total = sum(rec.timesheet_ids.mapped('unit_amount'))

    assignable_user_ids = fields.Many2many('res.users', compute='_compute_assignable_user_ids')

    @api.depends('department_id')
    def _compute_assignable_user_ids(self):
        user = self.env.user
        # Admins, Project Administrators AND Custom Managers all see ALL users
        is_admin_or_manager = (
            user.has_group('project.group_project_manager')
            or user.has_group('base.group_system')
            or user.has_group('custom_project.group_project_manager_custom')
        )

        allowed_users = self.env['res.users'].sudo().search([('share', '=', False), ('active', '=', True)])

        for task in self:
            task.assignable_user_ids = allowed_users


    @api.model
    def _search(self, domain, offset=0, limit=None, order=None):
        if self.env.su:
            return super()._search(domain, offset=offset, limit=limit, order=order)
        """
        Task visibility restriction:

        Tier 1 - System Administrator: Sees ALL tasks.
        Tier 2 - Project Administrator: Sees ALL tasks.

        Tier 3 - Custom Project Manager:
            → Sees tasks assigned directly to them (user_ids includes them).
            → Sees ALL tasks in projects they manage:
                  projects where they are Project Manager (user_id = me)
                  OR they are in Assigned To (assigned_user_ids).
            This lets managers track their own work AND monitor their team's tasks
            without seeing tasks from projects they have no relation to.

        Tier 4 - Project User:
            → Sees ONLY tasks assigned directly to them (user_ids includes them).
        """
        user = self.env.user

        # Tier 1 & 2: Admins see everything
        if user.has_group('base.group_system') or user.has_group('project.group_project_manager'):
            return super()._search(domain, offset=offset, limit=limit, order=order)

        # Bypass custom visibility filters if Odoo is looking for specific records 
        # (e.g. during read() or name_get() on relational fields) to avoid AccessErrors.
        is_specific_id_search = any(
            isinstance(term, tuple) and term[0] == 'id' and term[1] in ('=', 'in') 
            for term in domain if isinstance(term, tuple)
        )
        if is_specific_id_search:
            return super()._search(domain, offset=offset, limit=limit, order=order)

        # Tier 3: Custom Project Manager
        # Sees their own tasks + ALL tasks in projects they manage.
        # Uses sudo() to safely fetch managed project IDs without triggering
        # recursive project.project access checks inside task._search.
        if user.has_group('custom_project.group_project_manager_custom'):
            managed_project_ids = self.env['project.project'].sudo().search([
                '|',
                ('user_id', '=', user.id),
                ('assigned_user_ids', 'in', [user.id]),
            ]).ids

            visibility_domain = [
                '|',
                ('user_ids', 'in', [user.id]),          # tasks assigned to the manager
                ('project_id', 'in', managed_project_ids),  # all tasks in managed projects
            ]
            domain = visibility_domain + list(domain)
            return super()._search(domain, offset=offset, limit=limit, order=order)

        # Tier 4: Project User — see tasks assigned directly to them OR created by them
        visibility_domain = [
            '|',
            ('user_ids', 'in', [user.id]),
            ('create_uid', '=', user.id),
        ]
        domain = visibility_domain + list(domain)
        return super()._search(domain, offset=offset, limit=limit, order=order)



    def write(self, vals):
        if 'description' in vals:
            for task in self:
                old_desc = str(task.description or '').lower()
                new_desc = str(vals.get('description') or '').lower()
                if new_desc.count('<img') > old_desc.count('<img'):
                    task.message_post(body="Add the image in description", subtype_xmlid='mail.mt_note')

        stage_id = vals.get('stage_id')
        stage_obj = self.env['project.task.type'].browse(stage_id) if stage_id else None
        st_name = (stage_obj.name or '').lower() if stage_obj else ''
        is_done_flag = (
            vals.get('state') == '1_done' or
            (stage_obj and (stage_obj.fold or getattr(stage_obj, 'is_closed', False)))
        )
        if is_done_flag:
            vals['task_progress'] = '100'
            vals['state'] = '1_done'

        res = super().write(vals)

        if 'user_ids' in vals or 'parent_id' in vals:
            for task in self:
                if task.parent_id and task.user_ids:
                    new_users = task.user_ids - task.parent_id.user_ids
                    if new_users:
                        task.parent_id.sudo().write({
                            'user_ids': [(4, user.id) for user in new_users]
                        })

        recurrence_trigger_fields = {
            'recurring_task', 'repeat_interval', 'repeat_unit', 'repeat_type',
            'repeat_until', 'repeat_number', 'repeat_weekdays', 'repeat_month_day',
            'recurrence_time', 'date_deadline', 'recurrence_id',
        }
        if not self.env.context.get('skip_recurrence_schedule') and (recurrence_trigger_fields & set(vals.keys())):
            processed_recs = set()
            for task in self:
                if task.recurring_task and task.recurrence_id and not task.parent_id and task.recurrence_id.id not in processed_recs:
                    processed_recs.add(task.recurrence_id.id)
                    tz_name = self.env.user.tz or self.env.context.get('tz')
                    if tz_name and not self.env.su:
                        task.recurrence_id.sudo().recurrence_tz = tz_name
                    latest_task = self.sudo().search([
                        ('recurrence_id', '=', task.recurrence_id.id),
                        ('active', '=', True),
                        ('parent_id', '=', False),
                    ], order='id desc', limit=1) or task
                    task.recurrence_id.sudo()._schedule_next_occurrence(latest_task, from_user_save=True)
        return res

class ProjectTaskType(models.Model):
    _inherit = 'project.task.type'

    @api.model
    def search_fetch(self, domain, field_names, offset=0, limit=None, order=None):
        res = super().search_fetch(domain, field_names, offset, limit, order)
        done_stages = res.filtered(lambda s: s.name and s.name.lower() == 'done')
        if done_stages:
            other_stages = res - done_stages
            res = other_stages + done_stages
        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None, **read_kwargs):
        res = super().search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order, **read_kwargs)
        # Put 'Done' at the end of the list as a fallback
        if any(item.get('name') and str(item.get('name')).lower() == 'done' for item in res):
            done_items = [item for item in res if item.get('name') and str(item.get('name')).lower() == 'done']
            other_items = [item for item in res if not (item.get('name') and str(item.get('name')).lower() == 'done')]
            res = other_items + done_items
        return res


    @api.model
    def _search(self, domain, offset=0, limit=None, order=None):
        if self.env.su:
            return super()._search(domain, offset=offset, limit=limit, order=order)
        user = self.env.user

        # Admins see everything
        if user.has_group('base.group_system') or user.has_group('project.group_project_manager'):
            return super()._search(domain, offset=offset, limit=limit, order=order)

        # Bypass for specific ID searches
        is_specific_id_search = any(
            isinstance(term, tuple) and term[0] == 'id' and term[1] in ('=', 'in')
            for term in domain if isinstance(term, tuple)
        )
        if is_specific_id_search:
            return super()._search(domain, offset=offset, limit=limit, order=order)

        # Tier 3 (Manager) and Tier 4 (User) only see task stages for projects they are involved in.
        # Find project IDs where this user has assigned tasks safely via sudo()
        task_data = self.env['project.task'].sudo().search_read([
            ('user_ids', 'in', [user.id]),
            ('project_id', '!=', False),
        ], ['project_id'])
        assigned_task_project_ids = list(set(
            t['project_id'][0] for t in task_data if t.get('project_id')
        ))

        managed_project_domain = [
            '|', '|', '|', '|', '|',
            ('user_id', '=', user.id),
            ('assigned_user_ids', 'in', [user.id]),
            ('partner_id', '=', user.partner_id.id),
            ('create_uid', '=', user.id),
            ('message_partner_ids', 'in', [user.partner_id.id]),
            ('id', 'in', assigned_task_project_ids),
        ]
        
        # Get IDs of projects they can see
        allowed_project_ids = self.env['project.project'].sudo().search(managed_project_domain).ids

        visibility_domain = [
            '|', 
            ('project_ids', '=', False), # Global stages
            ('project_ids', 'in', allowed_project_ids) # Stages for their projects
        ]
        
        domain = visibility_domain + list(domain)
        return super()._search(domain, offset=offset, limit=limit, order=order)

class AccountAnalyticLine(models.Model):
    _inherit = 'account.analytic.line'

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            user_id = vals.get('user_id')
            if user_id and not vals.get('employee_id'):
                user = self.env['res.users'].sudo().browse(user_id)
                if user.exists():
                    employee = self.env['hr.employee'].sudo().search([('user_id', '=', user.id)], limit=1)
                    if not employee:
                        employee = self.env['hr.employee'].sudo().create({
                            'name': user.name,
                            'user_id': user.id,
                            'company_id': user.company_id.id or self.env.company.id,
                        })
                    vals['employee_id'] = employee.id
        return super().create(vals_list)

    def write(self, vals):
        if 'user_id' in vals and not vals.get('employee_id'):
            user_id = vals.get('user_id')
            if user_id:
                user = self.env['res.users'].sudo().browse(user_id)
                if user.exists():
                    employee = self.env['hr.employee'].sudo().search([('user_id', '=', user.id)], limit=1)
                    if not employee:
                        employee = self.env['hr.employee'].sudo().create({
                            'name': user.name,
                            'user_id': user.id,
                            'company_id': user.company_id.id or self.env.company.id,
                        })
                    vals['employee_id'] = employee.id
        return super().write(vals)

    @api.onchange('user_id')
    def _onchange_user_id_custom(self):
        if self.user_id:
            employee = self.env['hr.employee'].sudo().search([('user_id', '=', self.user_id.id)], limit=1)
            if employee:
                self.employee_id = employee.id

    def unlink(self):
        """Restrict task deletion across entire system:
        - Administrators & Project Managers can delete any task.
        - Regular users can only delete tasks they created (cannot delete assigned tasks created by others).
        """
        user = self.env.user
        is_admin_or_manager = bool(
            self.env.is_admin() or
            user.has_group('base.group_system') or
            user.has_group('base.group_erp_manager') or
            user.has_group('project.group_project_manager') or
            user.has_group('custom_project.group_project_manager_custom')
        )
        if not is_admin_or_manager:
            for task in self:
                if task.create_uid and task.create_uid.id != user.id:
                    raise UserError(_(
                        "You cannot delete the task '%(task_name)s' because you did not create it. Only Administrators, Managers, or the creator of the task can delete it.",
                        task_name=task.name
                    ))
        return super(ProjectTask, self).unlink()

class ProjectTaskRecurrence(models.Model):
    _inherit = 'project.task.recurrence'

    repeat_type = fields.Selection(
        selection_add=[('after', 'After')],
        ondelete={'after': 'set default'},
    )
    repeat_number = fields.Integer(string='Number of Repetitions', default=1)
    repeat_weekdays = fields.Char(string='Repeat Weekdays')
    repeat_month_day = fields.Integer(string='Day of Month', default=1)
    pending_task_id = fields.Many2one('project.task', string="Pending Task for Recurrence")
    next_recurrence_datetime = fields.Datetime(string="Next Recurrence Date/Time")
    recurrence_tz = fields.Char(string="Recurrence Timezone")

    def init(self):
        super().init()
        self.env.cr.execute("""
            ALTER TABLE project_task_recurrence
            ADD COLUMN IF NOT EXISTS repeat_number integer DEFAULT 1,
            ADD COLUMN IF NOT EXISTS recurrence_tz varchar,
            ADD COLUMN IF NOT EXISTS repeat_weekdays varchar,
            ADD COLUMN IF NOT EXISTS repeat_month_day integer DEFAULT 1;
        """)

    @api.constrains('repeat_type', 'repeat_until')
    def _check_repeat_until_date(self):
        today = fields.Date.today()
        for rec in self:
            if rec.repeat_type == 'until':
                if not rec.repeat_until:
                    raise ValidationError(_('Please select an end date for Until recurrence.'))
                if rec.repeat_until < today:
                    raise ValidationError(_('The end date should be in the future'))

    @api.model
    def _to_date(self, val):
        if not val:
            return False
        return val.date() if isinstance(val, datetime) else val

    def _get_recurrence_tz(self, occurrence_from=None):
        self.ensure_one()
        return (
            self.recurrence_tz
            or (occurrence_from and (occurrence_from.write_uid.tz or occurrence_from.create_uid.tz))
            or self.env.context.get('tz')
            or self.env.user.tz
            or 'Asia/Kolkata'
        )

    def _can_create_next_occurrence(self, next_date):
        self.ensure_one()
        if (self.repeat_interval or 0) <= 0:
            return False
        if self.repeat_type == 'until':
            return bool(self.repeat_until and next_date <= self.repeat_until)
        if self.repeat_type == 'after':
            existing_count = self.env['project.task'].sudo().with_context(active_test=False).search_count([
                ('recurrence_id', '=', self.id),
            ])
            return existing_count <= (self.repeat_number or 1)
        return True

    @api.model
    def _to_local_date(self, dt_val, user_tz):
        if not dt_val:
            return False
        if isinstance(dt_val, datetime):
            utc_dt = pytz.utc.localize(dt_val) if dt_val.tzinfo is None else dt_val
            return utc_dt.astimezone(user_tz).date()
        return dt_val

    @api.model
    def _clamp_month_date(self, year, month, dom):
        dom = max(1, min(31, int(dom or 1)))
        last_day = calendar.monthrange(year, month)[1]
        return date(year, month, min(dom, last_day))

    def _get_parsed_weekdays(self, fallback_weekday):
        self.ensure_one()
        parsed = []
        if self.repeat_weekdays:
            for part in str(self.repeat_weekdays).split(','):
                part = part.strip()
                if part.isdigit():
                    w = int(part)
                    if 0 <= w <= 6 and w not in parsed:
                        parsed.append(w)
        if not parsed:
            parsed = [fallback_weekday]
        return sorted(parsed)

    def _advance_next_date_from(self, base_date):
        self.ensure_one()
        interval = max(1, self.repeat_interval or 1)
        unit = self.repeat_unit or 'week'

        if unit == 'day':
            return base_date + relativedelta(days=interval)

        if unit == 'week':
            weekdays = self._get_parsed_weekdays(base_date.weekday())
            later_same_week = [w for w in weekdays if w > base_date.weekday()]
            if later_same_week:
                return base_date + timedelta(days=(later_same_week[0] - base_date.weekday()))
            base_monday = base_date - timedelta(days=base_date.weekday())
            next_week_monday = base_monday + timedelta(weeks=interval)
            return next_week_monday + timedelta(days=weekdays[0])

        if unit == 'month':
            dom = max(1, min(31, int(self.repeat_month_day or base_date.day)))
            if interval == 1:
                same_month_candidate = self._clamp_month_date(base_date.year, base_date.month, dom)
                if same_month_candidate > base_date:
                    return same_month_candidate
            target_month_first = date(base_date.year, base_date.month, 1) + relativedelta(months=interval)
            return self._clamp_month_date(target_month_first.year, target_month_first.month, dom)

        return base_date + self._get_recurrence_delta()

    def _compute_schedule_info(self, occurrence_from, from_user_save=False):
        self.ensure_one()
        tz_name = self._get_recurrence_tz(occurrence_from)
        try:
            user_tz = pytz.timezone(tz_name)
        except Exception:
            user_tz = pytz.timezone('Asia/Kolkata')

        now_utc = fields.Datetime.now()
        now_local = pytz.utc.localize(now_utc).astimezone(user_tz)
        today_local = now_local.date()

        rec_time = occurrence_from.recurrence_time or 0.0
        hours = int(rec_time) % 24
        minutes = int(round((rec_time - int(rec_time)) * 60))
        if minutes >= 60:
            hours = (hours + 1) % 24
            minutes = 0

        # Anchor schedule to task/recurrence creation date (NOT date_deadline, which may be +3 days in the future)
        task_created_local = self._to_local_date(occurrence_from.create_date, user_tz) or today_local
        rec_created_local = self._to_local_date(self.create_date, user_tz) or today_local
        anchor_date = max(task_created_local, rec_created_local)

        next_date = self._advance_next_date_from(anchor_date)
        if from_user_save:
            unit = self.repeat_unit or 'week'
            today_candidate_local = user_tz.localize(datetime.combine(today_local, time(hours, minutes)))
            if next_date < today_local:
                if unit == 'week':
                    weekdays = self._get_parsed_weekdays(today_local.weekday())
                    if today_local.weekday() in weekdays and today_candidate_local > now_local:
                        next_date = today_local
                    else:
                        next_date = self._advance_next_date_from(today_local)
                elif unit == 'month':
                    dom = max(1, min(31, int(self.repeat_month_day or today_local.day)))
                    if today_local == self._clamp_month_date(today_local.year, today_local.month, dom) and today_candidate_local > now_local:
                        next_date = today_local
                    else:
                        next_date = self._advance_next_date_from(today_local)
                else:
                    next_date = today_local if today_candidate_local > now_local else self._advance_next_date_from(today_local)

        local_dt = user_tz.localize(datetime.combine(next_date, time(hours, minutes)))
        utc_dt = local_dt.astimezone(pytz.utc).replace(tzinfo=None)
        return next_date, utc_dt, user_tz

    def _schedule_next_occurrence(self, occurrence_from, from_user_save=False):
        self.ensure_one()
        if not occurrence_from or not occurrence_from.exists() or not occurrence_from.recurring_task or not occurrence_from.active:
            self.write({
                'pending_task_id': False,
                'next_recurrence_datetime': False,
            })
            return False

        next_date, utc_dt, _user_tz = self._compute_schedule_info(occurrence_from, from_user_save=from_user_save)

        if not self._can_create_next_occurrence(next_date):
            self.write({
                'pending_task_id': False,
                'next_recurrence_datetime': False,
            })
            return False

        self.write({
            'pending_task_id': occurrence_from.id,
            'next_recurrence_datetime': utc_dt,
        })
        return utc_dt

    def _create_next_occurrence(self, occurrence_from):
        # Schedule time-based recurrence instead of creating immediately on task completion
        return self._schedule_next_occurrence(occurrence_from)

    def _create_next_occurrence_values(self, occurrence_from, target_date=None):
        target_date = target_date or self.env.context.get('recurrence_target_date')
        create_values = super()._create_next_occurrence_values(occurrence_from)
        if occurrence_from.parent_id:
            if target_date:
                cur_deadline = self._to_date(create_values.get('date_deadline'))
                if not cur_deadline or cur_deadline < target_date:
                    create_values['date_deadline'] = target_date
            create_values['state'] = '01_in_progress'
            create_values['task_progress'] = '0'
        else:
            if target_date:
                create_values['date_deadline'] = target_date
            create_values['state'] = '01_in_progress'
            create_values['task_progress'] = '0'
            create_values['recurring_task'] = True
            create_values['recurrence_time'] = occurrence_from.recurrence_time
        return create_values

    @api.model
    def _cron_generate_delayed_recurring_tasks(self):
        now_utc = fields.Datetime.now()

        # 1. Auto-schedule any active recurrences that don't have a pending schedule yet
        unscheduled = self.search([
            ('pending_task_id', '=', False),
            ('next_recurrence_datetime', '=', False),
            ('task_ids', '!=', False),
        ])
        for rec in unscheduled:
            latest_task = self.env['project.task'].sudo().search([
                ('recurrence_id', '=', rec.id),
                ('recurring_task', '=', True),
                ('active', '=', True),
                ('parent_id', '=', False),
            ], order='id desc', limit=1)
            if latest_task:
                rec._schedule_next_occurrence(latest_task)

        # 1b. Resync future pending schedules whose next_recurrence_datetime was pushed ahead by date_deadline
        future_pending = self.search([
            ('pending_task_id', '!=', False),
            ('next_recurrence_datetime', '>', now_utc),
        ])
        for rec in future_pending:
            pt = rec.pending_task_id.sudo()
            if pt.exists() and pt.recurring_task and pt.active:
                next_date, expected_utc, _tz = rec._compute_schedule_info(pt, from_user_save=False)
                if expected_utc and expected_utc < rec.next_recurrence_datetime and rec._can_create_next_occurrence(next_date):
                    rec.next_recurrence_datetime = expected_utc

        # 2. Generate due recurring tasks regardless of whether previous task is Done or not
        records = self.search([
            ('pending_task_id', '!=', False),
            ('next_recurrence_datetime', '<=', now_utc),
        ])
        for rec in records:
            task = rec.pending_task_id.sudo()
            if not task.exists() or not task.recurring_task or not task.active:
                task = self.env['project.task'].sudo().search([
                    ('recurrence_id', '=', rec.id),
                    ('recurring_task', '=', True),
                    ('active', '=', True),
                    ('parent_id', '=', False),
                ], order='id desc', limit=1)
                if not task:
                    rec.write({
                        'pending_task_id': False,
                        'next_recurrence_datetime': False,
                    })
                    continue

            tz_name = rec._get_recurrence_tz(task)
            try:
                user_tz = pytz.timezone(tz_name)
            except Exception:
                user_tz = pytz.timezone('Asia/Kolkata')

            today_local = pytz.utc.localize(now_utc).astimezone(user_tz).date()
            scheduled_local_date = pytz.utc.localize(rec.next_recurrence_datetime).astimezone(user_tz).date()
            target_date = scheduled_local_date if scheduled_local_date >= today_local else today_local

            # Preserve the original task's deadline lead-time (e.g. +3 days) from target_date
            task_created_local = rec._to_local_date(task.create_date, user_tz) or today_local
            task_deadline = rec._to_date(task.date_deadline)
            lead_days = max(0, (task_deadline - task_created_local).days) if task_deadline else 0
            new_deadline = target_date + timedelta(days=lead_days)

            if not rec._can_create_next_occurrence(target_date):
                rec.write({
                    'pending_task_id': False,
                    'next_recurrence_datetime': False,
                })
                continue

            target_day_start_utc = user_tz.localize(datetime.combine(target_date, time.min)).astimezone(pytz.utc).replace(tzinfo=None)
            already_created = self.env['project.task'].sudo().search_count([
                ('recurrence_id', '=', rec.id),
                ('id', '>', task.id),
                ('create_date', '>=', target_day_start_utc),
            ])
            if already_created:
                latest_task = self.env['project.task'].sudo().search([
                    ('recurrence_id', '=', rec.id),
                    ('recurring_task', '=', True),
                    ('active', '=', True),
                    ('parent_id', '=', False),
                ], order='id desc', limit=1) or task
                rec._schedule_next_occurrence(latest_task)
                continue

            copy_vals = rec.with_context(
                recurrence_target_date=new_deadline,
            )._create_next_occurrence_values(task, target_date=new_deadline)
            new_task = task.with_context(
                copy_project=True,
                skip_recurrence_schedule=True,
            ).sudo().copy(copy_vals)
            rec._schedule_next_occurrence(new_task)
