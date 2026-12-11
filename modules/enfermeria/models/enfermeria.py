# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class Enfermeria(models.Model):
    _name = 'enfermeria'
    _description = 'Registro de Enfermería'
    _order = 'id desc'

    name = fields.Char(
        string='Folio',
        readonly=True,
        copy=False,
        default='Nuevo',
    )

    company_id = fields.Many2one(
        'res.company',
        string='Empresa',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )

    fecha = fields.Date(
        string='Fecha',
        required=True,
        default=fields.Date.context_today,
    )

    atencion_id = fields.Many2one(
        'enfermeria.personal',
        string='Atención',
        ondelete='restrict',
    )

    employee_id = fields.Many2one(
        'hr.employee',
        string='No. Empleado',
        required=True,
        ondelete='restrict',
        context={'show_only_biometric_id': True},
    )

    employee_name = fields.Char(
        string='Nombre',
        related='employee_id.name',
        store=True,
        readonly=True,
    )

    department_id = fields.Many2one(
        'hr.department',
        string='Departamento',
        domain="[('company_id', '=', company_id)]",
        ondelete='restrict',
    )

    turno_id = fields.Many2one(
        'shift.management',
        string='Turno',
        domain="[('company_id', '=', company_id)]",
        ondelete='restrict',
    )

    jefe_inmediato_id = fields.Many2one(
        'hr.employee',
        string='Jefe inmediato',
        ondelete='restrict',
    )

    diagnostico = fields.Text(
        string='Diagnóstico',
    )

    tratamiento_ids = fields.One2many(
        'enfermeria.tratamiento.line',
        'enfermeria_id',
        string='Tratamiento',
    )

    @api.constrains('diagnostico')
    def _check_diagnostico_length(self):
        for record in self:
            if record.diagnostico and len(record.diagnostico) > 600:
                raise ValidationError(
                    _('El diagnóstico no puede exceder los 600 caracteres.')
                )

    @api.onchange('employee_id')
    def _onchange_employee_id(self):
        if not self.employee_id:
            self.department_id = False
            self.turno_id = False
            self.jefe_inmediato_id = False
            return

        if self.employee_id.company_id:
            self.company_id = self.employee_id.company_id
        self.department_id = self.employee_id.department_id
        self.turno_id = self.employee_id.turno_id
        self.jefe_inmediato_id = self.employee_id.parent_id

    @api.onchange('company_id')
    def _onchange_company_id(self):
        if self.department_id and self.department_id.company_id != self.company_id:
            self.department_id = False
        if self.turno_id and self.turno_id.company_id != self.company_id:
            self.turno_id = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'Nuevo') == 'Nuevo':
                vals['name'] = self.env['ir.sequence'].next_by_code('enfermeria') or 'Nuevo'
        return super().create(vals_list)


class EnfermeriaMedicamento(models.Model):
    _name = 'enfermeria.medicamento'
    _description = 'Medicamento de Enfermería'
    _order = 'name asc'

    name = fields.Char(
        string='Medicamento',
        required=True,
    )
    active = fields.Boolean(
        string='Activo',
        default=True,
    )

    _sql_constraints = [
        (
            'medicamento_name_unique',
            'unique(name)',
            'Este medicamento ya se encuentra registrado.',
        ),
    ]


class EnfermeriaTratamientoLine(models.Model):
    _name = 'enfermeria.tratamiento.line'
    _description = 'Línea de Tratamiento'
    _order = 'id asc'

    enfermeria_id = fields.Many2one(
        'enfermeria',
        string='Registro de Enfermería',
        required=True,
        ondelete='cascade',
    )

    medicamento_id = fields.Many2one(
        'enfermeria.medicamento',
        string='Medicamento',
        required=True,
        ondelete='restrict',
    )

    cantidad = fields.Float(
        string='Cantidad',
        required=True,
        default=1.0,
    )
