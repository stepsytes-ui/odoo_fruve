# -*- coding: utf-8 -*-

import logging
from odoo import models, fields

_logger = logging.getLogger(__name__)


class ResCompany(models.Model):
    _inherit = 'res.company'

    device_ids = fields.One2many(
        'zkteco.device',
        'company_id',
        string='Dispositivos Checadores'
    )

    timezone = fields.Selection(
        selection='_get_timezone_selection',
        string='Zona Horaria de la Empresa',
        default='America/Tijuana',
        help='Zona horaria utilizada para las checadas de asistencia de esta empresa'
    )

    attendance_reports_base_url = fields.Char(
        string='URL Base Reportes RH',
        help='URL opcional para enlaces de reportes/alertas de asistencia. '
             'Si no se define, se usa web.base.url del sistema.'
    )

    def _get_timezone_selection(self):
        """Devuelve lista de zonas horarias disponibles"""
        import pytz
        return [(tz, tz) for tz in pytz.all_timezones]

    def get_attendance_reports_base_url(self):
        self.ensure_one()
        base_url = (
            self.attendance_reports_base_url
            or self.env['ir.config_parameter'].sudo().get_param('web.base.url')
            or ''
        )
        return base_url.rstrip('/')

    def web_read(self, specification):
        """Al abrir la ficha de una empresa, consulta la hora de sus checadores."""
        if 'device_ids' in specification and self.env.context.get('check_zkteco_time', True):
            for company in self:
                if company.device_ids.filtered('ip_address'):
                    company.with_context(check_zkteco_time=False).action_check_devices_time(silent=True)
        return super().web_read(specification)

    def action_check_devices_time(self, silent=False):
        """Consulta la hora actual de todos los checadores de la empresa."""
        for company in self:
            if not company.device_ids:
                continue
            try:
                company.device_ids.sudo().action_check_device_time()
            except Exception as exc:
                _logger.warning(
                    "Error al consultar hora de checadores para empresa %s: %s",
                    company.name, exc,
                )
                if not silent:
                    raise
        return True

    def action_sync_all_devices_time(self):
        """Configura la hora correcta de la empresa en todos sus checadores."""
        for company in self:
            if company.device_ids:
                company.device_ids.sudo().action_sync_device_time()
        return True
