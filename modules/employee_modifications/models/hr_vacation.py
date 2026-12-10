# -*- coding: utf-8 -*-

from datetime import date, datetime, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


COUNT_ALL_DAYS_SHIFT_NAMES = {'ESPECIAL', 'SEGURIDAD'}


class HrVacation(models.Model):
    _name = 'hr.vacation'
    _description = 'Vacaciones de Empleado'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_from desc, id desc'

    name = fields.Char(
        string='Referencia',
        copy=False,
        readonly=True,
        default=lambda self: _('Nueva'),
        tracking=True,
    )

    employee_id = fields.Many2one(
        'hr.employee',
        string='Empleado',
        required=True,
        tracking=True,
        index=True,
    )

    biometric_id = fields.Char(
        string='Número de Empleado',
        related='employee_id.biometric_id',
        store=True,
        readonly=True,
    )

    employee_name = fields.Char(
        string='Nombre del Empleado',
        related='employee_id.name',
        store=True,
        readonly=True,
    )

    department_id = fields.Many2one(
        'hr.department',
        string='Departamento',
        related='employee_id.department_id',
        store=True,
        readonly=True,
    )

    turno_id = fields.Many2one(
        'shift.management',
        string='Turno',
        related='employee_id.turno_id',
        store=True,
        readonly=True,
    )

    expedient_id = fields.Many2one(
        'employee.expedient',
        string='Expediente',
        compute='_compute_expedient_id',
        store=True,
        readonly=True,
        help='Último expediente encontrado para el empleado.',
    )

    request_mode = fields.Selection(
        [
            ('range', 'Rango'),
            ('days', 'Por Días'),
        ],
        string='Modo',
        default='range',
        required=True,
        tracking=True,
    )

    supervisor_id = fields.Many2one(
        'res.users',
        string='Supervisor',
        tracking=True,
        help='Supervisor asignado (del grupo Supervisor Tiempo Extra)',
    )

    registered_by_id = fields.Many2one(
        'res.users',
        string='Registrado Por',
        default=lambda self: self.env.user,
        readonly=True,
        tracking=True,
    )

    company_id = fields.Many2one(
        'res.company',
        string='Compañía',
        default=lambda self: self.env.company,
        required=True,
    )

    date_from = fields.Date(
        string='Fecha Inicio',
        tracking=True,
        default=fields.Date.today,
    )

    date_to = fields.Date(
        string='Fecha Fin',
        tracking=True,
    )

    requested_day_ids = fields.One2many(
        'hr.vacation.requested.day',
        'vacation_id',
        string='Días Solicitados',
        copy=True,
    )

    vacation_modality = fields.Selection(
        [
            ('gozadas', 'Gozadas'),
            ('pagadas', 'Pagadas'),
            ('ambos', 'Ambos'),
        ],
        string='Modalidad',
        default='gozadas',
        tracking=True,
        help='Modalidad de la solicitud de vacaciones',
    )

    periodo = fields.Integer(
        string='Periodo',
        tracking=True,
        help='Años de antigüedad usados para calcular los días correspondientes.',
    )

    dias_correspondientes = fields.Float(
        string='Días Correspondientes',
        compute='_compute_dias_correspondientes',
        store=True,
        help='Días de vacaciones que corresponden según el periodo capturado.',
    )

    vacation_days_subtracted = fields.Boolean(
        string='Días Descontados',
        default=False,
        copy=False,
        help='Indica si esta vacación ya descontó días en el expediente.',
    )

    leave_auto_created = fields.Boolean(
        string='Ausencia Creada Automáticamente',
        default=False,
        copy=False,
        help='Indica si el hr.leave asociado fue creado automáticamente desde esta vacación '
             '(registrada directamente aquí, sin pasar por Time Off).',
    )

    duration_days = fields.Float(
        string='Duración (Días)',
        compute='_compute_duration',
        inverse='_inverse_duration_days',
        store=True,
        help='Duración en días de las vacaciones',
    )

    paid_duration_days = fields.Float(
        string='Duración Manual Pagadas',
        default=0.0,
        copy=True,
        help='Duración capturada manualmente cuando la modalidad es Pagadas.',
    )

    vacation_days_available = fields.Float(
        string='Días Disponibles',
        related='expedient_id.dias_vacaciones_disponibles',
        store=True,
        readonly=True,
        help='Días de vacaciones disponibles al momento de la solicitud',
    )

    employee_antiguedad = fields.Char(
        string='Antigüedad',
        related='expedient_id.antiguedad',
        store=True,
        readonly=True,
        help='Antigüedad del empleado al momento de la solicitud',
    )

    description = fields.Text(
        string='Descripción',
        tracking=True,
    )

    leave_id = fields.Many2one(
        'hr.leave',
        string='Ausencia Relacionada',
        readonly=True,
        help='Ausencia de tipo Vacaciones que creó este registro',
    )

    state = fields.Selection([
        ('draft', 'Borrador'),
        ('confirm', 'Confirmado'),
        ('validate1', 'Primera Aprobación'),
        ('validate', 'Aprobado'),
        ('refuse', 'Rechazado'),
        ('cancel', 'Cancelado'),
    ], string='Estado', default='draft', tracking=True, required=True)

    @api.depends('employee_id')
    def _compute_expedient_id(self):
        for record in self:
            expedient = self.env['employee.expedient'].search([
                ('employee_id', '=', record.employee_id.id),
            ], order='fecha_movimiento desc', limit=1) if record.employee_id else False
            record.expedient_id = expedient.id if expedient else False

    @api.depends('periodo')
    def _compute_dias_correspondientes(self):
        for record in self:
            record.dias_correspondientes = self.env['employee.expedient']._get_vacation_days_for_period(
                record.periodo
            )

    def _get_employee_defaults_from_expedient(self, employee):
        defaults = {
            'periodo': 0,
            'dias_correspondientes': 0.0,
        }
        if not employee:
            return defaults

        expedient = self.env['employee.expedient'].search([
            ('employee_id', '=', employee.id),
        ], order='fecha_movimiento desc', limit=1)

        if not expedient:
            return defaults

        years = 0
        if expedient.fecha_movimiento:
            years = relativedelta(date.today(), expedient.fecha_movimiento).years

        defaults['periodo'] = max(years, 0)
        defaults['dias_correspondientes'] = self.env['employee.expedient']._get_vacation_days_for_period(
            defaults['periodo']
        )
        return defaults

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        default_employee_id = res.get('employee_id') or self.env.context.get('default_employee_id')
        if not default_employee_id:
            return res

        employee = self.env['hr.employee'].browse(default_employee_id)
        if not employee.exists():
            return res

        defaults = self._get_employee_defaults_from_expedient(employee)
        if 'periodo' in fields_list and not res.get('periodo'):
            res['periodo'] = defaults['periodo']
        if 'dias_correspondientes' in fields_list and not res.get('dias_correspondientes'):
            res['dias_correspondientes'] = defaults['dias_correspondientes']
        return res

    @api.onchange('employee_id')
    def _onchange_employee_id_defaults(self):
        for record in self:
            if not record.employee_id:
                continue
            defaults = record._get_employee_defaults_from_expedient(record.employee_id)
            record.periodo = defaults['periodo']
            record.dias_correspondientes = defaults['dias_correspondientes']

    def _counts_all_days_for_shift(self):
        self.ensure_one()
        shift_name = (self.turno_id.turno_name or '').strip().upper() if self.turno_id else ''
        return shift_name in COUNT_ALL_DAYS_SHIFT_NAMES

    def _is_workday_for_shift(self, current_date):
        self.ensure_one()
        if self._counts_all_days_for_shift():
            return True

        shift = self.turno_id
        if not shift:
            return True

        day_map = {
            0: 'work_monday',
            1: 'work_tuesday',
            2: 'work_wednesday',
            3: 'work_thursday',
            4: 'work_friday',
            5: 'work_saturday',
            6: 'work_sunday',
        }
        field_name = day_map.get(current_date.weekday())
        return bool(field_name and getattr(shift, field_name, False))

    def _get_public_holiday_dates(self, date_from, date_to):
        """Días festivos (asueto de empresa) que caen dentro del rango dado.

        Se toman de resource.calendar.leaves (Días Festivos globales de Odoo),
        filtrados por la compañía y el calendario de trabajo del empleado.
        Las fechas se guardan en UTC, así que se convierten a la zona horaria
        del calendario/compañía antes de extraer el día calendario.
        """
        self.ensure_one()
        if not date_from or not date_to:
            return set()

        company = self.company_id or self.env.company
        calendar = self.employee_id.resource_calendar_id
        tz_name = (calendar.tz if calendar else False) \
            or company.resource_calendar_id.tz \
            or self.env.user.tz \
            or 'UTC'
        tz = pytz.timezone(tz_name)

        domain = [
            ('resource_id', '=', False),
            ('company_id', 'in', [company.id, False]),
            ('date_from', '<=', datetime.combine(date_to + timedelta(days=1), datetime.max.time())),
            ('date_to', '>=', datetime.combine(date_from - timedelta(days=1), datetime.min.time())),
        ]
        if calendar:
            domain += ['|', ('calendar_id', '=', calendar.id), ('calendar_id', '=', False)]

        holiday_dates = set()
        for leave in self.env['resource.calendar.leaves'].search(domain):
            current = pytz.utc.localize(leave.date_from).astimezone(tz).date()
            end = pytz.utc.localize(leave.date_to).astimezone(tz).date()
            while current <= end:
                if date_from <= current <= date_to:
                    holiday_dates.add(current)
                current += timedelta(days=1)
        return holiday_dates

    def _get_approved_leave_dates(self, date_from, date_to):
        """Active non-vacation leave dates that overlap this vacation period."""
        self.ensure_one()
        if not self.employee_id or not date_from or not date_to:
            return set()

        company = self.company_id or self.env.company
        calendar = self.employee_id.resource_calendar_id
        tz_name = (calendar.tz if calendar else False) \
            or company.resource_calendar_id.tz \
            or self.env.user.tz \
            or 'UTC'
        tz = pytz.timezone(tz_name)

        domain = [
            ('employee_id', '=', self.employee_id.id),
            ('state', 'in', ['confirm', 'validate1', 'validate']),
            ('holiday_status_id.name', '!=', 'Vacaciones'),
            ('date_from', '<=', datetime.combine(date_to + timedelta(days=2), datetime.max.time())),
            ('date_to', '>=', datetime.combine(date_from - timedelta(days=2), datetime.min.time())),
        ]
        if self.leave_id:
            domain.append(('id', '!=', self.leave_id.id))

        leave_dates = set()
        for leave in self.env['hr.leave'].search(domain):
            current = pytz.utc.localize(leave.date_from).astimezone(tz).date()
            end = pytz.utc.localize(leave.date_to).astimezone(tz).date()
            while current <= end:
                if date_from <= current <= date_to:
                    leave_dates.add(current)
                current += timedelta(days=1)
        return leave_dates

    @api.depends(
        'request_mode',
        'vacation_modality',
        'employee_id',
        'periodo',
        'dias_correspondientes',
        'paid_duration_days',
        'date_from',
        'date_to',
        'leave_id',
        'requested_day_ids.requested_date',
        'turno_id',
        'turno_id.turno_name',
        'turno_id.work_monday',
        'turno_id.work_tuesday',
        'turno_id.work_wednesday',
        'turno_id.work_thursday',
        'turno_id.work_friday',
        'turno_id.work_saturday',
        'turno_id.work_sunday',
    )
    def _compute_duration(self):
        for record in self:
            if record.vacation_modality == 'pagadas':
                record.duration_days = max(record.paid_duration_days, 0.0)
                continue

            if record.request_mode == 'days':
                selected_dates = sorted({line.requested_date for line in record.requested_day_ids if line.requested_date})
                if not selected_dates:
                    record.duration_days = 0.0
                    continue

                holiday_dates = record._get_public_holiday_dates(selected_dates[0], selected_dates[-1])
                leave_dates = record._get_approved_leave_dates(selected_dates[0], selected_dates[-1])
                count = 0.0
                for requested_date in selected_dates:
                    if requested_date in holiday_dates or requested_date in leave_dates:
                        continue
                    if record._is_workday_for_shift(requested_date):
                        count += 1.0
                record.duration_days = count
                continue

            if not record.date_from or not record.date_to:
                record.duration_days = 0.0
                continue

            if record.date_to < record.date_from:
                raise ValidationError(_('La fecha de fin no puede ser anterior a la fecha de inicio.'))

            holiday_dates = record._get_public_holiday_dates(record.date_from, record.date_to)
            leave_dates = record._get_approved_leave_dates(record.date_from, record.date_to)

            if record._counts_all_days_for_shift():
                total_days = (record.date_to - record.date_from).days + 1
                record.duration_days = max(total_days - len(holiday_dates | leave_dates), 0.0)
                continue

            count = 0.0
            current_date = record.date_from
            while current_date <= record.date_to:
                if current_date not in holiday_dates and current_date not in leave_dates and record._is_workday_for_shift(current_date):
                    count += 1.0
                current_date += timedelta(days=1)
            record.duration_days = count

    def _inverse_duration_days(self):
        for record in self:
            if record.vacation_modality == 'pagadas':
                record.paid_duration_days = max(record.duration_days or 0.0, 0.0)

    @api.onchange('request_mode', 'requested_day_ids')
    def _onchange_request_mode_requested_days(self):
        for record in self:
            if record.request_mode == 'days':
                selected_dates = sorted({line.requested_date for line in record.requested_day_ids if line.requested_date})
                record.date_from = selected_dates[0] if selected_dates else False
                record.date_to = selected_dates[-1] if selected_dates else False

    @api.constrains('request_mode', 'vacation_modality', 'date_from', 'date_to', 'requested_day_ids')
    def _check_request_mode(self):
        for record in self:
            if record.state == 'draft':
                continue

            if record.vacation_modality == 'pagadas':
                continue

            if record.request_mode == 'range':
                if not record.date_from or not record.date_to:
                    raise ValidationError(_('En modo Rango debe capturar fecha de inicio y fecha de fin.'))
                if record.date_to < record.date_from:
                    raise ValidationError(_('La fecha de fin no puede ser anterior a la fecha de inicio.'))
            elif record.request_mode == 'days' and not record.requested_day_ids:
                raise ValidationError(_('En modo Por Días debe seleccionar al menos un día.'))

    def action_open_requested_days_calendar(self):
        self.ensure_one()
        return {
            'name': _('Días Solicitados'),
            'type': 'ir.actions.act_window',
            'res_model': 'hr.vacation.requested.day',
            'view_mode': 'calendar,list,form',
            'domain': [('vacation_id', '=', self.id)],
            'context': {
                'default_vacation_id': self.id,
                'default_company_id': self.company_id.id,
            },
            'target': 'current',
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            employee_id = vals.get('employee_id')
            if employee_id:
                employee = self.env['hr.employee'].browse(employee_id)
                if employee.exists():
                    defaults = self._get_employee_defaults_from_expedient(employee)
                    if not vals.get('periodo'):
                        vals['periodo'] = defaults['periodo']
                    if not vals.get('dias_correspondientes'):
                        vals['dias_correspondientes'] = defaults['dias_correspondientes']

            if vals.get('name', _('Nueva')) == _('Nueva'):
                vals['name'] = self.env['ir.sequence'].next_by_code('hr.vacation') or _('Nueva')
        vacations = super(HrVacation, self).create(vals_list)
        vacations.filtered(lambda v: v.state == 'validate' and not v.vacation_days_subtracted)._apply_vacation_discount()
        vacations.filtered(lambda v: v.state == 'validate')._sync_time_off_and_attendance()
        return vacations

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for record in self:
            if record.vacation_modality == 'pagadas':
                continue
            if record.date_from and record.date_to and record.date_to < record.date_from:
                raise ValidationError(_('La fecha de fin debe ser posterior a la fecha de inicio.'))

    def _get_vacation_leave_type(self):
        return self.env['hr.leave.type'].sudo().search([('name', '=', 'Vacaciones')], limit=1)

    def _fix_absences_for_vacation(self):
        """Convierte a 'leave_vacation' las faltas ya generadas para el rango de esta vacación.

        Evita falsos positivos de faltas cuando la vacación se aprobó/registró
        después de que el cron de faltas ya corrió para esos días.
        """
        self.ensure_one()
        if not self.employee_id or not self.date_from or not self.date_to:
            return

        company = self.company_id or self.env.company
        calendar = self.employee_id.resource_calendar_id
        tz_name = (calendar.tz if calendar else False) \
            or company.resource_calendar_id.tz \
            or 'UTC'
        try:
            tz = pytz.timezone(tz_name)
        except pytz.UnknownTimeZoneError:
            tz = pytz.utc

        day_start_local = tz.localize(datetime.combine(self.date_from, datetime.min.time()))
        day_end_local = tz.localize(datetime.combine(self.date_to, datetime.max.time()))
        day_start_utc = day_start_local.astimezone(pytz.utc)
        day_end_utc = day_end_local.astimezone(pytz.utc)

        absence_records = self.env['hr.attendance'].search([
            ('employee_id', '=', self.employee_id.id),
            ('punctuality_status', '=', 'absence'),
            ('check_in', '>=', fields.Datetime.to_string(day_start_utc)),
            ('check_in', '<=', fields.Datetime.to_string(day_end_utc)),
        ])
        excluded_dates = self._get_public_holiday_dates(self.date_from, self.date_to)
        excluded_dates.update(self._get_approved_leave_dates(self.date_from, self.date_to))
        vacation_absences = absence_records.filtered(
            lambda attendance: fields.Datetime.context_timestamp(
                self, attendance.check_in
            ).date() not in excluded_dates
        )
        if vacation_absences:
            vacation_absences.with_context(skip_attendance_sync=True).write({
                'punctuality_status': 'leave_vacation',
            })

    def _create_backing_leave(self):
        """Crea el hr.leave que respalda esta vacación cuando fue registrada
        directamente aquí (sin pasar por Time Off), para que el empleado se
        marque como 'en vacaciones' en las vistas estándar de Odoo.
        """
        self.ensure_one()
        leave_type = self._get_vacation_leave_type()
        if not leave_type:
            raise ValidationError(_(
                'No se encontró el tipo de ausencia "Vacaciones" para sincronizar con Time Off.'
            ))

        leave = self.env['hr.leave'].with_context(
            skip_vacation_creation=True,
            skip_vacation_balance_sync=True,
        ).create({
            'employee_id': self.employee_id.id,
            'holiday_status_id': leave_type.id,
            'request_date_from': self.date_from,
            'request_date_to': self.date_to,
            'vacation_modality': self.vacation_modality,
            'name': self.description or self.name,
        })
        leave.with_context(
            skip_vacation_creation=True,
            skip_vacation_balance_sync=True,
        ).write({'state': 'validate'})
        self.with_context(
            skip_vacation_balance_sync=True,
            skip_vacation_leave_sync=True,
        ).write({
            'leave_id': leave.id,
            'leave_auto_created': True,
        })

    def _sync_time_off_and_attendance(self):
        """Mantiene sincronizado el hr.leave de respaldo y corrige asistencias
        marcadas como falta cuando la vacación se aprueba directamente aquí.
        """
        for record in self:
            if record.vacation_modality == 'pagadas' or not record.date_from or not record.date_to:
                continue

            if record.state == 'validate':
                if not record.leave_id:
                    record._create_backing_leave()
                elif record.leave_auto_created and record.leave_id.state != 'validate':
                    record.leave_id.with_context(
                        skip_vacation_creation=True,
                        skip_vacation_balance_sync=True,
                    ).write({'state': 'validate'})
                record._fix_absences_for_vacation()
            elif record.state in ('draft', 'refuse', 'cancel') and record.leave_auto_created and record.leave_id:
                if record.leave_id.state != 'refuse':
                    record.leave_id.with_context(
                        skip_vacation_creation=True,
                        skip_vacation_balance_sync=True,
                    ).write({'state': 'refuse'})

    def _apply_vacation_discount(self):
        for record in self:
            if (
                (record.leave_id and not record.leave_auto_created)
                or record.vacation_days_subtracted
                or record.state != 'validate'
            ):
                continue
            if not record.expedient_id:
                raise ValidationError(_(
                    'No se encontró un expediente activo para el empleado %s.'
                ) % (record.employee_id.name or ''))
            if record.duration_days <= 0:
                raise ValidationError(_('La vacación debe tener al menos 1 día para descontar saldo.'))

            new_used_days = record.expedient_id.dias_vacaciones_utilizados + record.duration_days
            record.expedient_id.write({'dias_vacaciones_utilizados': new_used_days})
            record.with_context(skip_vacation_balance_sync=True).write({'vacation_days_subtracted': True})

    def _revert_vacation_discount(self):
        for record in self:
            if not record.vacation_days_subtracted:
                continue
            if not record.expedient_id:
                continue

            new_used_days = max(record.expedient_id.dias_vacaciones_utilizados - record.duration_days, 0.0)
            record.expedient_id.write({'dias_vacaciones_utilizados': new_used_days})
            record.with_context(skip_vacation_balance_sync=True).write({'vacation_days_subtracted': False})

    def write(self, vals):
        res = super(HrVacation, self).write(vals)

        if self.env.context.get('skip_vacation_balance_sync'):
            return res

        for record in self:
            if record.state == 'validate' and not record.vacation_days_subtracted:
                record._apply_vacation_discount()
            elif record.state in ['draft', 'refuse', 'cancel'] and record.vacation_days_subtracted:
                record._revert_vacation_discount()

        if not self.env.context.get('skip_vacation_leave_sync'):
            self._sync_time_off_and_attendance()
        return res

    def action_draft(self):
        self.write({'state': 'draft'})

    def action_reset_approved_to_draft(self):
        """Allow reverting approved vacations back to draft.

        The write flow already restores deducted days when state moves to draft.
        """
        self.filtered(lambda r: r.state in ['validate', 'validate1']).write({'state': 'draft'})

    def action_confirm(self):
        self.write({'state': 'confirm'})

    def action_validate(self):
        self.write({'state': 'validate'})

    def action_refuse(self):
        self.write({'state': 'refuse'})

    def action_cancel(self):
        self.write({'state': 'cancel'})

    def action_open_leave(self):
        self.ensure_one()
        if self.leave_id:
            return {
                'name': 'Solicitud de Vacaciones',
                'type': 'ir.actions.act_window',
                'res_model': 'hr.leave',
                'res_id': self.leave_id.id,
                'view_mode': 'form',
                'target': 'current',
            }


class HrVacationRequestedDay(models.Model):
    _name = 'hr.vacation.requested.day'
    _description = 'Días Solicitados de Vacaciones'
    _order = 'requested_date asc, id asc'

    vacation_id = fields.Many2one(
        'hr.vacation',
        string='Vacación',
        required=True,
        ondelete='cascade',
    )

    company_id = fields.Many2one(
        related='vacation_id.company_id',
        store=True,
        readonly=True,
    )

    requested_date = fields.Date(
        string='Fecha',
        required=True,
        index=True,
    )

    name = fields.Char(
        string='Referencia',
        compute='_compute_name',
        store=True,
    )

    day_name = fields.Char(
        string='Día',
        compute='_compute_day_name',
        store=False,
    )

    @api.depends('requested_date', 'vacation_id.name')
    def _compute_name(self):
        for record in self:
            if record.requested_date:
                record.name = '%s - %s' % (
                    record.vacation_id.name or _('Vacación'),
                    record.requested_date.strftime('%Y-%m-%d'),
                )
            else:
                record.name = record.vacation_id.name or _('Día solicitado')

    @api.depends('requested_date')
    def _compute_day_name(self):
        weekday_labels = [
            _('Lunes'),
            _('Martes'),
            _('Miércoles'),
            _('Jueves'),
            _('Viernes'),
            _('Sábado'),
            _('Domingo'),
        ]
        for record in self:
            if record.requested_date:
                record.day_name = weekday_labels[record.requested_date.weekday()]
            else:
                record.day_name = False

    @api.onchange('requested_date')
    def _onchange_requested_date(self):
        for record in self:
            if record.requested_date and (not record.name or record.name == _('Nueva')):
                record.name = record.requested_date.strftime('%Y-%m-%d')

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        requested_date = res.get('requested_date') or self.env.context.get('default_requested_date') or self.env.context.get('date_start') or self.env.context.get('default_date_start')
        if requested_date and not res.get('name'):
            requested_date_value = fields.Date.to_date(requested_date)
            if requested_date_value:
                res['name'] = requested_date_value.strftime('%Y-%m-%d')
        return res
