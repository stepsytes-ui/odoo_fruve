from odoo import models, fields


class FruveMaintenanceEvidence(models.Model):
    _name = 'fruve.maintenance.evidence'
    _description = 'Evidencia Fotográfica de Mantenimiento'
    _order = 'id asc'

    request_id = fields.Many2one(
        'fruve.maintenance.request',
        string='Orden de Mantenimiento',
        required=True,
        ondelete='cascade',
    )
    tipo = fields.Selection([
        ('antes', 'Antes del mantenimiento'),
        ('despues', 'Después del mantenimiento'),
    ], string='Etapa', required=True, default='antes')
    name = fields.Char(string='Descripción')
    image = fields.Image(string='Imagen', required=True, max_width=1920, max_height=1920)
