# -*- coding: utf-8 -*-

from odoo import _, fields, models
from odoo.exceptions import AccessError, ValidationError


class EmployeeEvaluationRejectWizard(models.TransientModel):
    _name = 'employee.evaluation.reject.wizard'
    _description = 'Wizard para Rechazar Evaluación'

    evaluation_id = fields.Many2one(
        'employee.evaluation',
        string='Evaluación',
        required=True,
    )
    rejection_reason = fields.Text(
        string='Motivo del rechazo',
        required=True,
    )

    def action_reject(self):
        if not self.env.user.has_group('hr.group_hr_user'):
            raise AccessError(
                _('Solo los usuarios del grupo Recursos Humanos pueden rechazar evaluaciones.')
            )
        self.ensure_one()
        if self.evaluation_id.state != 'submitted':
            raise ValidationError(
                _('Solo las evaluaciones enviadas pueden rechazarse.')
            )
        self.evaluation_id.write({
            'state': 'rejected',
            'rejection_reason': self.rejection_reason,
        })
        return {'type': 'ir.actions.act_window_close'}
