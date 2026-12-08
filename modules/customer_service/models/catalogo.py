# -*- coding: utf-8 -*-

import base64
import logging

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

_logger = logging.getLogger(__name__)


class CustomerServiceCatalogo(models.Model):
    _name = 'customer_service.catalogo'
    _description = 'Catálogo'
    _order = 'create_date desc, id desc'
    _rec_name = 'won'

    won = fields.Char(
        string='WON',
        readonly=True,
        copy=False,
        default='/',
        index=True,
    )
    bill_of_lading = fields.Char(string='Bill of Lading')
    maquila_si = fields.Boolean(string='Sí', default=False)
    maquila_no = fields.Boolean(string='No', default=True)
    cliente_id = fields.Many2one(
        'res.partner',
        string='Nombre Cliente',
        index=True,
    )
    planta_asignada_id = fields.Many2one(
        'res.company',
        string='Planta Asignada',
        default=lambda self: self.env.company,
    )
    direccion_entrega = fields.Text(
        string='Dirección de Entrega',
        compute='_compute_direccion_entrega',
        store=True,
        readonly=False,
    )
    po = fields.Char(string='PO')
    fecha_entrega = fields.Date(string='Fecha Entrega')
    mensaje_pedido = fields.Char(
        string='Mensaje de Pedido',
        size=250,
    )
    pedido_editado = fields.Date(string='Pedido Editado')
    editado_por_id = fields.Many2one(
        'res.users',
        string='Editado por',
        default=lambda self: self.env.user,
        readonly=True,
    )
    purchase_request_id = fields.Many2one(
        'purchase.request',
        string='Orden de Compra',
    )
    orden_compra_pdf = fields.Binary(
        string='PDF Orden de Compra',
        attachment=True,
    )
    orden_compra_pdf_filename = fields.Char(string='Nombre archivo OC')
    line_ids = fields.One2many(
        'customer_service.catalogo.line',
        'catalogo_id',
        string='Líneas',
    )
    comentarios = fields.Text(string='Comentarios')
    state = fields.Selection(
        [
            ('pendiente', 'Pendiente'),
            ('aprobado', 'Aprobado'),
        ],
        string='Estado',
        default='pendiente',
        required=True,
        copy=False,
    )

    @api.onchange('maquila_si')
    def _onchange_maquila_si(self):
        if self.maquila_si:
            self.maquila_no = False
        elif not self.maquila_no:
            self.maquila_no = True

    @api.onchange('maquila_no')
    def _onchange_maquila_no(self):
        if self.maquila_no:
            self.maquila_si = False
        elif not self.maquila_si:
            self.maquila_si = True

    @api.constrains('mensaje_pedido')
    def _check_mensaje_pedido_length(self):
        for rec in self:
            if rec.mensaje_pedido and len(rec.mensaje_pedido) > 250:
                raise ValidationError(
                    _('El campo Mensaje de Pedido no puede exceder 250 caracteres.')
                )

    @api.depends('cliente_id', 'planta_asignada_id')
    def _compute_direccion_entrega(self):
        for rec in self:
            address = ''
            partner = rec.cliente_id or rec.planta_asignada_id.partner_id
            if partner:
                address = partner._display_address(without_company=True).strip()
            rec.direccion_entrega = address

    def _generate_purchase_order_pdf(self, purchase_request):
        if not purchase_request:
            return False, False
        try:
            pdf_content, _report_format = self.env['ir.actions.report']._render_qweb_pdf(
                'Warehouse_Management.action_report_purchase_order',
                [purchase_request.id],
            )
            filename = f"Orden_de_compra_{purchase_request.name or purchase_request.id}.pdf"
            return base64.b64encode(pdf_content), filename
        except Exception as err:
            _logger.warning(
                'No se pudo generar el PDF de la orden de compra %s: %s',
                purchase_request.name,
                err,
            )
            return False, False

    @api.onchange('purchase_request_id')
    def _onchange_purchase_request_id(self):
        if not self.purchase_request_id:
            self.orden_compra_pdf = False
            self.orden_compra_pdf_filename = False
            return
        pdf_b64, filename = self._generate_purchase_order_pdf(self.purchase_request_id)
        if pdf_b64:
            self.orden_compra_pdf = pdf_b64
            self.orden_compra_pdf_filename = filename

    def action_adjuntar_oc_pdf(self):
        self.ensure_one()
        if not self.purchase_request_id:
            raise ValidationError(_('Seleccione primero una Orden de Compra.'))
        pdf_b64, filename = self._generate_purchase_order_pdf(self.purchase_request_id)
        if not pdf_b64:
            raise ValidationError(
                _('No se pudo generar el PDF de la Orden de Compra seleccionada.')
            )
        self.write({
            'orden_compra_pdf': pdf_b64,
            'orden_compra_pdf_filename': filename,
        })

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('won') or vals['won'] == '/':
                vals['won'] = (
                    self.env['ir.sequence'].next_by_code('customer_service.catalogo.won')
                    or '/'
                )
            if not vals.get('editado_por_id'):
                vals['editado_por_id'] = self.env.user.id
            if vals.get('purchase_request_id') and not vals.get('orden_compra_pdf'):
                pr = self.env['purchase.request'].browse(vals['purchase_request_id'])
                pdf_b64, filename = self._generate_purchase_order_pdf(pr)
                if pdf_b64:
                    vals['orden_compra_pdf'] = pdf_b64
                    vals['orden_compra_pdf_filename'] = filename
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('purchase_request_id') and 'orden_compra_pdf' not in vals:
            pr = self.env['purchase.request'].browse(vals['purchase_request_id'])
            pdf_b64, filename = self._generate_purchase_order_pdf(pr)
            if pdf_b64:
                vals['orden_compra_pdf'] = pdf_b64
                vals['orden_compra_pdf_filename'] = filename
        return super().write(vals)

    def action_aprobar(self):
        self.ensure_one()
        if not self.line_ids:
            raise ValidationError(
                _('Debe agregar al menos una línea antes de aprobar el catálogo.')
            )
        wizard_lines = [
            (
                0,
                0,
                {
                    'catalogo_line_id': line.id,
                    'libras_enviadas': line.libras_enviadas or line.libras_solicitadas,
                },
            )
            for line in self.line_ids
        ]
        wizard = self.env['customer_service.catalogo.aprobar.wizard'].create({
            'catalogo_id': self.id,
            'line_ids': wizard_lines,
        })
        return {
            'name': _('Aprobar Catálogo - Libras Enviadas'),
            'type': 'ir.actions.act_window',
            'res_model': 'customer_service.catalogo.aprobar.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_pendiente(self):
        self.write({'state': 'pendiente'})


class CustomerServiceCatalogoLine(models.Model):
    _name = 'customer_service.catalogo.line'
    _description = 'Línea de Catálogo'
    _order = 'id'

    catalogo_id = fields.Many2one(
        'customer_service.catalogo',
        string='Catálogo',
        required=True,
        ondelete='cascade',
        index=True,
    )
    # Sección Presentación
    tipo_empaque = fields.Selection(
        [
            ('bags', 'Bags'),
            ('cases', 'Cases'),
            ('cups', 'Cups'),
            ('drums', 'Drums'),
            ('mix', 'Mix'),
            ('pails', 'Pails'),
            ('totes', 'Totes'),
            ('tubs', 'Tubs'),
        ],
        string='Presentación',
    )
    cantidad_presentacion = fields.Integer(string='Cantidad')
    libras_por_tarima = fields.Float(string='Libras x Tarima', digits=(16, 2))
    product_id = fields.Many2one(
        'compras.product',
        string='Producto',
    )
    # Sección Libras y Precio
    libras_solicitadas = fields.Float(string='Libras Solicitadas', digits=(16, 2))
    libras_enviadas = fields.Float(string='Libras Enviadas', digits=(16, 2))
    libras_pendientes = fields.Float(
        string='Libras Pendientes',
        digits=(16, 2),
        compute='_compute_libras_pendientes',
        store=True,
    )
    libras_producidas = fields.Float(string='Libras Producidas', digits=(16, 2))
    precio = fields.Float(
        string='Precio',
        digits=(16, 2),
        compute='_compute_precio',
        store=True,
        readonly=False,
    )
    inc_flete = fields.Selection(
        [('si', 'Sí'), ('no', 'No')],
        string='Inc. Flete',
        default='no',
    )

    @api.depends('product_id')
    def _compute_precio(self):
        for line in self:
            line.precio = line.product_id.unit_price or 0.0

    @api.depends('libras_solicitadas', 'libras_enviadas', 'catalogo_id.state')
    def _compute_libras_pendientes(self):
        for line in self:
            if line.catalogo_id.state == 'aprobado':
                line.libras_pendientes = 0.0
            else:
                solicitadas = line.libras_solicitadas or 0.0
                enviadas = line.libras_enviadas or 0.0
                line.libras_pendientes = max(0.0, solicitadas - enviadas)


class CustomerServiceCatalogoAprobarWizard(models.TransientModel):
    _name = 'customer_service.catalogo.aprobar.wizard'
    _description = 'Asistente para Aprobar Catálogo'

    catalogo_id = fields.Many2one(
        'customer_service.catalogo',
        string='Catálogo',
        required=True,
    )
    line_ids = fields.One2many(
        'customer_service.catalogo.aprobar.wizard.line',
        'wizard_id',
        string='Líneas',
    )

    def action_confirmar(self):
        self.ensure_one()
        for wline in self.line_ids:
            if wline.libras_enviadas < 0:
                raise ValidationError(
                    _('Las libras enviadas no pueden ser negativas.')
                )
            wline.catalogo_line_id.write({
                'libras_enviadas': wline.libras_enviadas,
            })
        self.catalogo_id.write({'state': 'aprobado'})
        return {'type': 'ir.actions.act_window_close'}


class CustomerServiceCatalogoAprobarWizardLine(models.TransientModel):
    _name = 'customer_service.catalogo.aprobar.wizard.line'
    _description = 'Línea del Asistente para Aprobar Catálogo'

    wizard_id = fields.Many2one(
        'customer_service.catalogo.aprobar.wizard',
        string='Asistente',
        required=True,
        ondelete='cascade',
    )
    catalogo_line_id = fields.Many2one(
        'customer_service.catalogo.line',
        string='Línea de Catálogo',
        required=True,
        ondelete='cascade',
    )
    product_id = fields.Many2one(
        'compras.product',
        string='Producto',
        related='catalogo_line_id.product_id',
        readonly=True,
    )
    libras_solicitadas = fields.Float(
        string='Libras Solicitadas',
        related='catalogo_line_id.libras_solicitadas',
        readonly=True,
    )
    libras_enviadas = fields.Float(
        string='Libras Enviadas',
        digits=(16, 2),
        required=True,
    )
