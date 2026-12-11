# -*- coding: utf-8 -*-
from odoo import models


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    def _compute_display_name(self):
        if self.env.context.get('show_only_biometric_id'):
            for employee in self:
                employee.display_name = employee.biometric_id or employee.name
        else:
            super()._compute_display_name()
 