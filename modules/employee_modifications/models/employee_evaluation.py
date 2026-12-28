# -*- coding: utf-8 -*-

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, ValidationError


RATING_VALUES = {
    'excellent': 10,
    'good': 8,
    'regular': 7,
    'deficient': 5,
}

EVALUATION_FACTORS = {
    'social': [
        'Integración grupal',
        'Disponibilidad de aprender',
        'Presentación personal',
        'Interés y desempeño',
        'Sentido de pertenencia',
        'Manejo de conflictos',
    ],
    'administrative': [
        'Puntualidad',
        'Faltas',
        'Enfermedades',
        'Disponibilidad de laborar',
        'Horas extras',
        'Conocimiento y cumplimiento',
        'Disponibilidad en capacitación',
    ],
    'responsibilities': [
        'Orden y limpieza en área de trabajo',
        'Cumplimiento de estándares de calidad',
        'Cumplimiento de buenas prácticas',
        'Portar adecuadamente equipo de trabajo',
        'Respeto a su horario de comida',
        'Cumplimiento de reglamento y políticas de la empresa',
        'Conocimiento de HACCP',
    ],
    'uniform': [
        'Cumplimiento con el uso de uniforme',
    ],
    'position': [
        'RECIBIR, TRASLADAR Y VACIAR PRODUCTO',
        'COLOCACIÓN DE BINS EN SU LUGAR',
        'VACIAR Y ENJUAGAR TINA DE LAVADO AL TÉRMINO DE LA JORNADA',
        'SEPARACIÓN DE PRODUCTO AGLOMERADO',
        'SENTIDO COMÚN',
        'PROACTIVO',
    ],
    'training': [
        'Cumplió satisfactoriamente los puntos marcados en su check list',
    ],
}

EVALUATION_LINE_MODELS = {
    'employee.evaluation.social.line': 'social',
    'employee.evaluation.administrative.line': 'administrative',
    'employee.evaluation.responsibility.line': 'responsibilities',
    'employee.evaluation.uniform.line': 'uniform',
    'employee.evaluation.position.line': 'position',
    'employee.evaluation.training.line': 'training',
}


def _default_factor_commands(factor_type):
    return [
        (0, 0, {
            'name': label,
            'sequence': (index + 1) * 10,
        })
        for index, label in enumerate(EVALUATION_FACTORS[factor_type])
    ]


class EmployeeEvaluationLineMixin(models.AbstractModel):
    _name = 'employee.evaluation.line.mixin'
    _description = 'Factor de Evaluación de Empleado'
    _order = 'sequence, id'

    evaluation_id = fields.Many2one(
        'employee.evaluation',
        string='Evaluación',
        required=True,
        ondelete='cascade',
        index=True,
    )
    name = fields.Char(string='Factor', required=True, readonly=True)
    sequence = fields.Integer(default=10)
    excellent = fields.Boolean(string='Excelente (10)')
    good = fields.Boolean(string='Bien (8)')
    regular = fields.Boolean(string='Regular (7)')
    deficient = fields.Boolean(string='Deficiente (5)')
    score = fields.Integer(
        string='Puntaje',
        compute='_compute_score',
        store=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        factor_type = EVALUATION_LINE_MODELS.get(self._name)
        factor_labels = EVALUATION_FACTORS.get(factor_type, [])
        for vals in vals_list:
            if vals.get('name'):
                continue

            sequence = vals.get('sequence') or 0
            factor_index = sequence // 10 - 1
            if factor_index < 0 or factor_index >= len(factor_labels):
                raise ValidationError(
                    _('No se pudo determinar el factor de evaluación para la secuencia %s.')
                    % sequence
                )
            vals['name'] = factor_labels[factor_index]

        return super().create(vals_list)

    @api.depends('excellent', 'good', 'regular', 'deficient')
    def _compute_score(self):
        for line in self:
            line.score = next((
                RATING_VALUES[key]
                for key in RATING_VALUES
                if getattr(line, key)
            ), 0)

    @api.onchange('excellent')
    def _onchange_excellent(self):
        if self.excellent:
            self.good = self.regular = self.deficient = False

    @api.onchange('good')
    def _onchange_good(self):
        if self.good:
            self.excellent = self.regular = self.deficient = False

    @api.onchange('regular')
    def _onchange_regular(self):
        if self.regular:
            self.excellent = self.good = self.deficient = False

    @api.onchange('deficient')
    def _onchange_deficient(self):
        if self.deficient:
            self.excellent = self.good = self.regular = False

    @api.constrains('excellent', 'good', 'regular', 'deficient')
    def _check_single_rating(self):
        for line in self:
            if sum(bool(getattr(line, key)) for key in RATING_VALUES) > 1:
                raise ValidationError(
                    _('Solo puede seleccionar una escala por factor: %s.') % line.name
                )


class EmployeeEvaluationSocialLine(models.Model):
    _name = 'employee.evaluation.social.line'
    _description = 'Factor Social Laboral'
    _inherit = 'employee.evaluation.line.mixin'


class EmployeeEvaluationAdministrativeLine(models.Model):
    _name = 'employee.evaluation.administrative.line'
    _description = 'Factor de Controles Administrativos'
    _inherit = 'employee.evaluation.line.mixin'


class EmployeeEvaluationResponsibilityLine(models.Model):
    _name = 'employee.evaluation.responsibility.line'
    _description = 'Factor de Responsabilidades'
    _inherit = 'employee.evaluation.line.mixin'


class EmployeeEvaluationUniformLine(models.Model):
    _name = 'employee.evaluation.uniform.line'
    _description = 'Factor de Uniforme'
    _inherit = 'employee.evaluation.line.mixin'


class EmployeeEvaluationPositionLine(models.Model):
    _name = 'employee.evaluation.position.line'
    _description = 'Factor Específico del Puesto'
    _inherit = 'employee.evaluation.line.mixin'


class EmployeeEvaluationTrainingLine(models.Model):
    _name = 'employee.evaluation.training.line'
    _description = 'Factor de Check List de Entrenamiento'
    _inherit = 'employee.evaluation.line.mixin'


class EmployeeEvaluation(models.Model):
    _name = 'employee.evaluation'
    _description = 'Evaluación de Desempeño'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'evaluation_start_date desc, id desc'

    name = fields.Char(
        string='Evaluación',
        compute='_compute_name',
        store=True,
    )
    employee_id = fields.Many2one(
        'hr.employee',
        string='Empleado',
        required=True,
        tracking=True,
        ondelete='cascade',
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        related='employee_id.company_id',
        string='Empresa',
        store=True,
        readonly=True,
        index=True,
    )
    biometric_id = fields.Char(
        related='employee_id.biometric_id',
        string='No. de empleado',
        store=True,
        readonly=True,
    )
    employee_name = fields.Char(
        related='employee_id.name',
        string='Nombre del colaborador',
        store=True,
        readonly=True,
    )
    job_id = fields.Many2one(
        'hr.job',
        related='employee_id.job_id',
        string='Puesto',
        store=True,
        readonly=True,
    )
    department_id = fields.Many2one(
        'hr.department',
        related='employee_id.department_id',
        string='Departamento',
        store=True,
        readonly=True,
    )
    work_location_id = fields.Many2one(
        'hr.work.location',
        related='employee_id.work_location_id',
        string='Oficina',
        store=True,
        readonly=True,
    )
    area_id = fields.Many2one(
        'hr.area',
        related='employee_id.area_id',
        string='Área',
        store=True,
        readonly=True,
    )
    admission_date = fields.Date(
        string='Fecha de ingreso',
        compute='_compute_admission_date',
        store=True,
        readonly=True,
    )
    evaluation_period = fields.Integer(
        string='Periodo de evaluación',
        required=True,
        default=1,
        help='Número del periodo evaluado.',
        tracking=True,
    )
    evaluation_start_date = fields.Date(
        string='Fecha inicial',
        required=True,
        default=fields.Date.today,
        tracking=True,
    )
    evaluation_end_date = fields.Date(
        string='Fecha final',
        required=True,
        default=fields.Date.today,
        tracking=True,
    )

    social_line_ids = fields.One2many(
        'employee.evaluation.social.line',
        'evaluation_id',
        string='Social laboral',
        default=lambda self: _default_factor_commands('social'),
    )
    administrative_line_ids = fields.One2many(
        'employee.evaluation.administrative.line',
        'evaluation_id',
        string='Controles administrativos',
        default=lambda self: _default_factor_commands('administrative'),
    )
    responsibility_line_ids = fields.One2many(
        'employee.evaluation.responsibility.line',
        'evaluation_id',
        string='Responsabilidades',
        default=lambda self: _default_factor_commands('responsibilities'),
    )
    uniform_applies = fields.Boolean(string='Aplica uniforme')
    uniform_line_ids = fields.One2many(
        'employee.evaluation.uniform.line',
        'evaluation_id',
        string='Uniforme',
        default=lambda self: _default_factor_commands('uniform'),
    )
    position_line_ids = fields.One2many(
        'employee.evaluation.position.line',
        'evaluation_id',
        string='Específicas del puesto',
        default=lambda self: _default_factor_commands('position'),
    )
    training_checklist_applies = fields.Boolean(string='Aplica check list de entrenamiento')
    training_line_ids = fields.One2many(
        'employee.evaluation.training.line',
        'evaluation_id',
        string='Check list de entrenamiento',
        default=lambda self: _default_factor_commands('training'),
    )

    social_subtotal = fields.Integer(
        string='Subtotal SOCIAL-LABORAL',
        compute='_compute_totals',
        store=True,
    )
    administrative_subtotal = fields.Integer(
        string='Subtotal CONTROLES ADMINISTRATIVOS',
        compute='_compute_totals',
        store=True,
    )
    responsibility_subtotal = fields.Integer(
        string='Subtotal RESPONSABILIDADES',
        compute='_compute_totals',
        store=True,
    )
    uniform_subtotal = fields.Integer(
        string='Subtotal UNIFORME',
        compute='_compute_totals',
        store=True,
    )
    position_subtotal = fields.Integer(
        string='Subtotal ESPECÍFICAS DEL PUESTO',
        compute='_compute_totals',
        store=True,
    )
    training_subtotal = fields.Integer(
        string='Subtotal CHECK LIST DE ENTRENAMIENTO',
        compute='_compute_totals',
        store=True,
    )
    minimum_score = fields.Float(
        string='Calificación mínima para aprobar',
        default=85.0,
        readonly=True,
    )
    total_points = fields.Integer(
        string='Total de puntos',
        compute='_compute_totals',
        store=True,
    )
    maximum_points = fields.Integer(
        string='Puntos máximos aplicables',
        compute='_compute_totals',
        store=True,
    )
    obtained_percentage = fields.Float(
        string='Porcentaje obtenido',
        compute='_compute_totals',
        store=True,
        digits=(5, 2),
    )
    approved = fields.Boolean(
        string='Cumple calificación mínima',
        compute='_compute_totals',
        store=True,
    )
    state = fields.Selection(
        [
            ('draft', 'Borrador'),
            ('submitted', 'Solicitud Enviada'),
            ('approved', 'Aprobada'),
            ('rejected', 'Rechazada'),
        ],
        string='Estado de aprobación',
        default='draft',
        required=True,
        readonly=True,
        copy=False,
        tracking=True,
    )
    rejection_reason = fields.Text(
        string='Motivo del rechazo',
        copy=False,
        tracking=True,
    )
    registered_by_id = fields.Many2one(
        'res.users',
        string='Registrada por',
        default=lambda self: self.env.user,
        readonly=True,
        copy=False,
    )
    comments = fields.Text(string='Comentarios')

    received_job_description = fields.Selection(
        [('yes', 'Sí'), ('no', 'No')],
        string='Recibió su descripción de puesto o descripción de funciones',
    )
    received_materials = fields.Selection(
        [('yes', 'Sí'), ('no', 'No')],
        string='Recibió los materiales necesarios y suficientes para desempeñar su función',
    )
    assigned_workplace = fields.Selection(
        [('yes', 'Sí'), ('no', 'No')],
        string='Se le asignó un lugar digno para trabajar',
    )
    workplace_comments = fields.Text(string='Comentarios')
    general_observations = fields.Text(string='Observaciones generales del jefe inmediato')
    continue_evaluation = fields.Selection(
        [('yes', 'Sí'), ('no', 'No')],
        string='La persona evaluada debe continuar en proceso de evaluación',
    )
    continue_evaluation_reason = fields.Text(
        string='¿Por qué debe continuar en evaluación?',
    )
    terminate_employee = fields.Selection(
        [('yes', 'Sí'), ('no', 'No')],
        string='La persona evaluada debe darse de baja',
    )
    terminate_employee_reason = fields.Text(
        string='¿Por qué debe darse de baja?',
    )
    permanent_contract = fields.Selection(
        [('yes', 'Sí'), ('no', 'No')],
        string='La persona evaluada debe firmar contrato indeterminado con la empresa',
    )
    permanent_contract_reason = fields.Text(
        string='¿Por qué se recomienda esta decisión?',
    )

    @api.depends('employee_id', 'evaluation_period')
    def _compute_name(self):
        for evaluation in self:
            employee = evaluation.employee_id.name or _('Sin empleado')
            evaluation.name = _('%s - Periodo %s') % (
                employee,
                evaluation.evaluation_period or 0,
            )

    @api.depends('employee_id', 'employee_id.fecha_ingreso_manual')
    def _compute_admission_date(self):
        for evaluation in self:
            evaluation.admission_date = (
                evaluation.employee_id.get_fecha_ingreso()
                if evaluation.employee_id
                else False
            )

    @api.depends(
        'social_line_ids.score',
        'administrative_line_ids.score',
        'responsibility_line_ids.score',
        'uniform_applies',
        'uniform_line_ids.score',
        'position_line_ids.score',
        'training_checklist_applies',
        'training_line_ids.score',
        'minimum_score',
    )
    def _compute_totals(self):
        for evaluation in self:
            evaluation.social_subtotal = sum(evaluation.social_line_ids.mapped('score'))
            evaluation.administrative_subtotal = sum(evaluation.administrative_line_ids.mapped('score'))
            evaluation.responsibility_subtotal = sum(evaluation.responsibility_line_ids.mapped('score'))
            evaluation.uniform_subtotal = (
                sum(evaluation.uniform_line_ids.mapped('score'))
                if evaluation.uniform_applies else 0
            )
            evaluation.position_subtotal = sum(evaluation.position_line_ids.mapped('score'))
            evaluation.training_subtotal = (
                sum(evaluation.training_line_ids.mapped('score'))
                if evaluation.training_checklist_applies else 0
            )
            evaluation.total_points = sum((
                evaluation.social_subtotal,
                evaluation.administrative_subtotal,
                evaluation.responsibility_subtotal,
                evaluation.uniform_subtotal,
                evaluation.position_subtotal,
                evaluation.training_subtotal,
            ))
            evaluation.maximum_points = (
                len(evaluation.social_line_ids)
                + len(evaluation.administrative_line_ids)
                + len(evaluation.responsibility_line_ids)
                + len(evaluation.position_line_ids)
                + (len(evaluation.uniform_line_ids) if evaluation.uniform_applies else 0)
                + (len(evaluation.training_line_ids) if evaluation.training_checklist_applies else 0)
            ) * 10
            evaluation.obtained_percentage = (
                (evaluation.total_points / evaluation.maximum_points) * 100
                if evaluation.maximum_points else 0.0
            )
            evaluation.approved = evaluation.obtained_percentage >= evaluation.minimum_score

    @api.constrains('evaluation_start_date', 'evaluation_end_date')
    def _check_evaluation_dates(self):
        for evaluation in self:
            if (
                evaluation.evaluation_start_date
                and evaluation.evaluation_end_date
                and evaluation.evaluation_end_date < evaluation.evaluation_start_date
            ):
                raise ValidationError(
                    _('La fecha final no puede ser anterior a la fecha inicial.')
                )

    @api.constrains('evaluation_period')
    def _check_evaluation_period(self):
        for evaluation in self:
            if evaluation.evaluation_period < 1:
                raise ValidationError(_('El periodo de evaluación debe ser mayor que cero.'))

    @api.constrains(
        'continue_evaluation',
        'continue_evaluation_reason',
        'terminate_employee',
        'terminate_employee_reason',
    )
    def _check_decision_reasons(self):
        for evaluation in self:
            if (
                evaluation.continue_evaluation == 'yes'
                and not evaluation.continue_evaluation_reason
            ):
                raise ValidationError(
                    _('Indique por qué el colaborador debe continuar en proceso de evaluación.')
                )
            if evaluation.terminate_employee == 'yes' and not evaluation.terminate_employee_reason:
                raise ValidationError(
                    _('Indique por qué el colaborador debe darse de baja.')
                )

    def action_print_evaluation(self):
        self.ensure_one()
        return self.env.ref(
            'employee_modifications.report_employee_evaluation'
        ).report_action(self)

    def action_submit(self):
        for evaluation in self:
            if evaluation.state != 'draft':
                raise ValidationError(
                    _('Solo las evaluaciones en borrador pueden enviarse.')
                )
            evaluation.write({'state': 'submitted', 'rejection_reason': False})

    def write(self, vals):
        if (
            self.env.user.has_group('employee_modifications.group_supervisor')
            and not self.env.user.has_group('hr.group_hr_user')
            and self.filtered(lambda evaluation: evaluation.state != 'draft')
        ):
            raise AccessError(
                _('Las evaluaciones enviadas, aprobadas o rechazadas solo pueden modificarlas Recursos Humanos.')
            )
        return super().write(vals)

    def _check_hr_approval_access(self):
        if not self.env.user.has_group('hr.group_hr_user'):
            raise AccessError(
                _('Solo los usuarios del grupo Recursos Humanos pueden aprobar o rechazar evaluaciones.')
            )

    def action_approve(self):
        self._check_hr_approval_access()
        for evaluation in self:
            if evaluation.state != 'submitted':
                raise ValidationError(
                    _('Solo las evaluaciones enviadas pueden aprobarse.')
                )
            evaluation.write({'state': 'approved'})

    def action_reject(self):
        self.ensure_one()
        self._check_hr_approval_access()
        if self.state != 'submitted':
            raise ValidationError(
                _('Solo las evaluaciones enviadas pueden rechazarse.')
            )
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'employee.evaluation.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_evaluation_id': self.id},
        }

    def action_reset_to_draft(self):
        self._check_hr_approval_access()
        for evaluation in self:
            if evaluation.state in ('draft', 'submitted'):
                raise ValidationError(
                    _('Solo las evaluaciones aprobadas o rechazadas pueden regresar a borrador.')
                )
            evaluation.write({'state': 'draft', 'rejection_reason': False})
