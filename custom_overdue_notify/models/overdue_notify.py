from odoo import models, api, fields
from markupsafe import Markup
from datetime import timedelta
import logging

_logger = logging.getLogger(__name__)


class CustomOverdueNotify(models.AbstractModel):
    _name = 'custom.overdue.notify'
    _description = 'Overdue Task Web Notification Sender'

    @api.model
    def send_overdue_notifications(self):
        """
        Scheduled action entry point.
        Finds all overdue active tasks and sends a grouped web notification
        to each assigned user via the push_notification_system module.
        """
        today = fields.Date.context_today(self)

        # 1. Fetch all overdue, active, non-done tasks with their assignees
        overdue_tasks = self.env['project.task'].sudo().search([
            ('active', '=', True),
            ('date_deadline', '<', today),
            ('state', 'not in', ['1_done', '1_canceled']),
        ])

        if not overdue_tasks:
            _logger.info('[OverdueNotify] No overdue tasks found. Skipping notifications.')
            return

        _logger.info('[OverdueNotify] Found %d overdue task(s). Processing...', len(overdue_tasks))

        # 2. Group tasks by assigned user
        user_task_map = {}  # { user_id: [task, ...] }
        for task in overdue_tasks:
            for user in task.user_ids:
                if user.active and not user.share:
                    user_task_map.setdefault(user.id, []).append(task)

        if not user_task_map:
            _logger.info('[OverdueNotify] No internal users assigned to overdue tasks.')
            return

        # 3. Send one grouped notification per user
        notification_manager = self.env['notification.manager'].sudo()
        my_tasks_act = self.env.ref('custom_mytask.action_my_tasks_dashboard', raise_if_not_found=False)
        act_id = my_tasks_act.id if my_tasks_act else 414

        for user_id, tasks in user_task_map.items():
            count = len(tasks)

            title = f'⚠️ {count} Overdue Task{"s" if count > 1 else ""}'
            action_href = f"/odoo/action-{act_id}?status=overdue&assignee_id={user_id}"
            message = Markup(
                f'You have {count} overdue task{"s" if count > 1 else ""} '
                f'that require{"" if count > 1 else "s"} your immediate attention:<br/>'
                f'<a href="{action_href}" data-action="overdue_tasks" data-user-id="{user_id}" class="o_overdue_tasks_link" style="color: #017e84; font-weight: bold; text-decoration: underline; cursor: pointer;">View Overdue Tasks</a>'
            )

            try:
                notification_manager.send_push_notification(
                    user_ids=[user_id],
                    title=title,
                    message=message,
                    notification_type='warning',
                )
                _logger.info(
                    '[OverdueNotify] Notification sent to user_id=%d (%d overdue tasks)',
                    user_id, count
                )
            except Exception as e:
                _logger.error(
                    '[OverdueNotify] Failed to send notification to user_id=%d: %s',
                    user_id, e
                )

        _logger.info('[OverdueNotify] Done. Notified %d user(s).', len(user_task_map))

    @api.model
    def _next_utc_datetime(self, hour, minute):
        """Return the next UTC datetime at the given hour and minute."""
        now_utc = fields.Datetime.now()
        candidate = now_utc.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if candidate <= now_utc:
            candidate += timedelta(days=1)
        return candidate

    @api.model
    def _sync_overdue_cron_schedules(self):
        """Align morning (10:00 AM IST) and afternoon (4:00 PM IST) cron schedules on install/upgrade."""
        morning_cron = self.env.ref(
            'custom_overdue_notify.ir_cron_overdue_task_notify',
            raise_if_not_found=False,
        )
        if morning_cron:
            vals = {}
            if morning_cron.name == 'Overdue Task Web Notifier':
                vals['name'] = 'Overdue Task Web Notifier (10:00 AM IST)'
            if (
                not morning_cron.nextcall
                or morning_cron.nextcall.year <= 2024
                or (morning_cron.nextcall.hour == 5 and morning_cron.nextcall.minute == 0)
            ):
                vals['nextcall'] = self._next_utc_datetime(4, 30)
            if vals:
                morning_cron.sudo().write(vals)

        evening_cron = self.env.ref(
            'custom_overdue_notify.ir_cron_overdue_task_notify_evening',
            raise_if_not_found=False,
        )
        if evening_cron:
            vals = {}
            if evening_cron.name == 'Overdue Task Web Notifier (6:00 PM IST)':
                vals['name'] = 'Overdue Task Web Notifier (4:00 PM IST)'
            if (
                not evening_cron.nextcall
                or evening_cron.nextcall.year <= 2024
                or (evening_cron.nextcall.hour == 12 and evening_cron.nextcall.minute == 30)
            ):
                vals['nextcall'] = self._next_utc_datetime(10, 30)
            if vals:
                evening_cron.sudo().write(vals)
