# -*- coding: utf-8 -*-

from odoo import models, fields, api


class ZkTecoCommandQueue(models.Model):
    _name = 'zkteco.command.queue'
    _description = 'Cola de Comandos ADMS para Checadores ZKTeco'
    _order = 'id desc'

    device_id = fields.Many2one(
        'zkteco.device',
        string='Dispositivo',
        required=True,
        ondelete='cascade',
        index=True,
    )
    serial_number = fields.Char(
        string='Número de Serie',
        related='device_id.serial_number',
        store=True,
        index=True,
    )
    command_type = fields.Selection(
        selection=[
            ('set_time', 'Sincronizar Hora'),
            ('info', 'Consultar Info'),
            ('custom', 'Comando Personalizado'),
        ],
        string='Tipo de Comando',
        required=True,
        default='set_time',
    )
    command_text = fields.Char(
        string='Comando ADMS',
        help='Texto del comando enviado en /iclock/getrequest (sin el prefijo C:<id>:).',
    )
    state = fields.Selection(
        selection=[
            ('pending', 'Pendiente'),
            ('sent', 'Enviado'),
            ('done', 'Ejecutado'),
            ('error', 'Error'),
            ('cancelled', 'Cancelado'),
        ],
        string='Estado',
        default='pending',
        required=True,
        index=True,
    )
    return_code = fields.Char(string='Código de Retorno')
    response_data = fields.Text(string='Respuesta del Checador')
    sent_at = fields.Datetime(string='Enviado el')
    executed_at = fields.Datetime(string='Ejecutado el')

    @api.model
    def enqueue_set_time(self, device):
        """Encola un comando ADMS SET OPTIONS DateTime para el dispositivo.

        Cancela comandos `set_time` pendientes anteriores del mismo dispositivo
        para evitar acumular comandos si el checador estuvo desconectado.
        """
        pending = self.sudo().search([
            ('device_id', '=', device.id),
            ('command_type', '=', 'set_time'),
            ('state', '=', 'pending'),
        ])
        if pending:
            pending.write({'state': 'cancelled'})

        expected_dt = device._get_expected_local_datetime()
        cmd_text = f"SET OPTIONS DateTime={expected_dt.strftime('%Y-%m-%d %H:%M:%S')}"
        return self.sudo().create({
            'device_id': device.id,
            'command_type': 'set_time',
            'command_text': cmd_text,
            'state': 'pending',
        })

    def get_payload_for_delivery(self):
        """Devuelve la línea de comando formateada para /iclock/getrequest.

        Para comandos `set_time`, recalcula la hora actual de la empresa en el
        momento exacto en que el checador consulta `/iclock/getrequest`.
        """
        self.ensure_one()
        cmd_text = self.command_text or ''
        if self.command_type == 'set_time' and self.device_id:
            expected_dt = self.device_id._get_expected_local_datetime()
            cmd_text = f"SET OPTIONS DateTime={expected_dt.strftime('%Y-%m-%d %H:%M:%S')}"
            if cmd_text != self.command_text:
                self.command_text = cmd_text
        return f"C:{self.id}:{cmd_text}"
