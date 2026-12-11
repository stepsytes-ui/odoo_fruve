# -*- coding: utf-8 -*-
from odoo import fields, models


class EnfermeriaPersonal(models.Model):
    _name = 'enfermeria.personal'
    _description = 'Personal de Enfermería'
    _rec_name = 'employee_id'
    _order = 'employee_id asc'

    employee_id = fields.Many2one(
        'hr.employee',
        string='Empleado',
        required=True,
        ondelete='restrict',
    )

    company_id = fields.Many2one(
        'res.company',
        string='Empresa',
        related='employee_id.company_id',
        store=True,
        readonly=True,
    )

    active = fields.Boolean(
        string='Activo',
        default=True,
    )

    _sql_constraints = [
        (
            'personal_employee_unique',
            'unique(employee_id)',
            'Este empleado ya está registrado en el personal de enfermería.',
        ),
    ]
