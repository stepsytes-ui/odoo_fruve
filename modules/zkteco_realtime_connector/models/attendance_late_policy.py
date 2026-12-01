import unicodedata
from datetime import datetime, time, timedelta

import pytz

from odoo import fields


NO_LATE_LEAVE_NAMES = {
    'descanso',
    'permiso pagado',
    'permiso pagado por horas',
    'permiso parcial pagado',
    'permiso retardo',
    'vacaciones',
    'maternidad',
    'paternidad',
    'incapacidad',
    'tiempo personal por enfermedad',
    'suspension',
    'permiso por cumpleanos',
    'permiso por matrimonio',
    'ausencia justificada',
    'ausencia justificada (otro)',
}

NET_EXEMPT_LEAVE_NAMES = {
    'permiso pagado',
    'permiso pagado por horas',
    'permiso parcial pagado',
    'permiso retardo',
    'permiso por cumpleanos',
    'permiso por matrimonio',
}

NO_LATE_ATTENDANCE_STATUSES = {
    'leave_day_off',
    'leave_paid',
    'leave_hours_paid',
    'leave_vacation',
    'leave_maternity',
    'leave_paternity',
    'leave_sickness',
    'leave_sickness_paid',
    'leave_suspension',
    'leave_birthday',
    'leave_marriage',
    'leave_other',
}

def normalize_leave_name(name):
    normalized = unicodedata.normalize('NFKD', (name or '').strip().lower())
    return ' '.join(''.join(
        char for char in normalized if not unicodedata.combining(char)
    ).split())


def _is_work_day(employee, target_date):
    shift = employee.sudo().turno_id
    if not shift:
        return False
    if (shift.turno_name or '').strip().upper() in {'ESPECIAL', 'SEGURIDAD'}:
        return True
    fields_by_weekday = (
        'work_monday',
        'work_tuesday',
        'work_wednesday',
        'work_thursday',
        'work_friday',
        'work_saturday',
        'work_sunday',
    )
    return bool(getattr(shift, fields_by_weekday[target_date.weekday()], False))


def _day_utc_range(company_tz, target_date):
    if isinstance(company_tz, str):
        try:
            company_tz = pytz.timezone(company_tz)
        except pytz.UnknownTimeZoneError:
            company_tz = pytz.timezone('America/Tijuana')
    start_local = company_tz.localize(datetime.combine(target_date, time.min))
    end_local = company_tz.localize(datetime.combine(target_date, time.max))
    return (
        fields.Datetime.to_string(start_local.astimezone(pytz.utc)),
        fields.Datetime.to_string(end_local.astimezone(pytz.utc)),
    )


def _is_public_holiday(env, start_utc, end_utc):
    return bool(env['resource.calendar.leaves'].sudo().search([
        ('resource_id', '=', False),
        ('date_from', '<=', end_utc),
        ('date_to', '>=', start_utc),
    ], limit=1))


def count_net_deduction_days(env, employee, date_from, date_to, company_tz):
    """Cuenta días completos que deben restarse del neto semanal."""
    leave_model = env['hr.leave'].sudo()
    attendance_model = env['hr.attendance'].sudo()
    vacation_model = env['hr.vacation'].sudo()
    deduction_days = 0
    current_date = date_from

    while current_date <= date_to:
        if not _is_work_day(employee, current_date):
            current_date += timedelta(days=1)
            continue

        start_utc, end_utc = _day_utc_range(company_tz, current_date)
        if _is_public_holiday(env, start_utc, end_utc):
            current_date += timedelta(days=1)
            continue

        leaves = leave_model.search([
            ('employee_id', '=', employee.id),
            ('state', '=', 'validate'),
            ('date_from', '<=', end_utc),
            ('date_to', '>=', start_utc),
        ])
        leave_names = {
            normalize_leave_name(leave.holiday_status_id.name)
            for leave in leaves
            if leave.holiday_status_id
        }

        has_non_deductible_leave = bool(leave_names & NET_EXEMPT_LEAVE_NAMES)
        has_no_late_leave = bool(leave_names & NO_LATE_LEAVE_NAMES)
        if has_no_late_leave and not has_non_deductible_leave:
            deduction_days += 1
            current_date += timedelta(days=1)
            continue

        if not leaves:
            deductible_statuses = list(NO_LATE_ATTENDANCE_STATUSES - {
                'leave_paid',
                'leave_hours_paid',
                'leave_birthday',
                'leave_marriage',
            })
            if attendance_model.search([
                ('employee_id', '=', employee.id),
                ('check_in', '>=', start_utc),
                ('check_in', '<=', end_utc),
                ('punctuality_status', 'in', deductible_statuses),
            ], limit=1):
                deduction_days += 1
                current_date += timedelta(days=1)
                continue

            if 'date_from' in vacation_model._fields:
                manual_domain = [
                    ('employee_id', '=', employee.id),
                    ('state', '=', 'validate'),
                    ('leave_id', '=', False),
                ]
                manual_vacation = vacation_model
                if (
                    'request_mode' in vacation_model._fields
                    and 'requested_day_ids' in vacation_model._fields
                ):
                    manual_vacation = vacation_model.search(manual_domain + [
                        ('request_mode', '=', 'days'),
                        ('requested_day_ids.requested_date', '=', fields.Date.to_string(current_date)),
                    ], limit=1)
                if not manual_vacation:
                    manual_vacation = vacation_model.search(manual_domain + [
                        ('date_from', '<=', fields.Date.to_string(current_date)),
                        ('date_to', '>=', fields.Date.to_string(current_date)),
                    ], limit=1)
                if manual_vacation:
                    deduction_days += 1

        current_date += timedelta(days=1)

    return deduction_days
