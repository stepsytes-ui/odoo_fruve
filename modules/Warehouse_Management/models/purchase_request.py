import base64
import logging
import time
import unicodedata
import xml.etree.ElementTree as ET

import requests

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from odoo.tools.image import image_data_uri
from odoo.tools.sql import column_exists

_logger = logging.getLogger(__name__)

_BANXICO_FIX_URL = 'https://www.banxico.org.mx/rsscb/rss?BMXC_canal=fix&BMXC_idioma=es'
_BANXICO_CB_VALUE_TAG = '{http://staging.bis.org/rss-cb/1.0/}value'
_BANXICO_CACHE = {'ts': 0.0, 'rate': 0.0}
_BANXICO_CACHE_TTL = 3600


class PurchaseRequest(models.Model):
    _name = 'purchase.request'
    _description = 'Solicitud de Compra'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string='Folio',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('Nuevo'),
    )
    company_id = fields.Many2one(
        'res.company',
        string='Empresa',
        required=True,
        default=lambda self: self.env.company,
        tracking=True,
    )
    company_selector = fields.Selection(
        selection='_selection_allowed_companies',
        string='Empresa',
        compute='_compute_company_selector',
        inverse='_inverse_company_selector',
    )
    create_date = fields.Datetime(string='Fecha Creación', readonly=True)
    department_id = fields.Many2one(
        'hr.department',
        string='Departamento',
        domain="[('company_id', '=', company_id)]",
    )
    solicitante_id = fields.Many2one(
        'hr.employee',
        string='Solicitante',
        required=True,
        default=lambda self: self.env.user.employee_id,
        domain=lambda self: self._get_solicitante_domain(),
    )

    def _get_solicitante_domain(self):
        return [
            ('company_id', '=', self.env.company.id),
            ('active', '=', True),
        ]
    supervisor_id = fields.Many2one(
        'employee.supervisor',
        string='Supervisor de Área',
        domain=lambda self: self._get_supervisor_domain(),
    )
    authorizer_id = fields.Many2one(
        'hr.employee',
        string='Autoriza',
        domain=lambda self: self._get_authorizer_domain(),
    )

    def _get_supervisor_domain(self):
        return [
            ('company_id', '=', self.env.company.id),
            ('active', '=', True),
        ]

    def _get_authorizer_domain(self):
        return [
            ('company_id', '=', self.env.company.id),
            ('active', '=', True),
        ]
    comments = fields.Text(string='Comentarios')
    decision_comments = fields.Text(
        string='Otros Comentarios',
        help='Comentarios registrados al aprobar o rechazar la orden de compra.',
        readonly=True,
        copy=False,
    )
    decision_comment_user_id = fields.Many2one(
        'res.users',
        string='Comentario registrado por',
        readonly=True,
        copy=False,
    )
    decision_comment_date = fields.Datetime(
        string='Fecha del comentario',
        readonly=True,
        copy=False,
    )
    payment_type = fields.Selection(
        [
            ('contado', 'Contado'),
            ('credito', 'Crédito'),
        ],
        string='Tipo de Pago',
        required=True,
        default='contado',
    )
    currency_type = fields.Selection(
        [
            ('mxn', 'Pesos (MXN)'),
            ('usd', 'Dólares (USD)'),
        ],
        string='Moneda',
        required=True,
        default='mxn',
    )
    usd_exchange_rate = fields.Float(
        string='Valor del Dólar',
        digits=(16, 4),
        default=lambda self: self._default_usd_exchange_rate(),
        readonly=True,
        copy=False,
        help='Tipo de cambio FIX de Banxico (USD a MXN) al momento de realizar la compra.',
    )
    project_id = fields.Many2one(
        'project.project',
        string='Proyecto',
        domain="[('company_id', '=', company_id)]",
    )
    work_order_id = fields.Many2one(
        'project.task',
        string='# Orden de trabajo',
        domain="[('project_id', '=', project_id), ('company_id', '=', company_id)]",
    )
    invoice_folio = fields.Char(string='Folio de factura')
    line_ids = fields.One2many(
        'purchase.request.line',
        'request_id',
        string='Productos / Servicios',
    )
    first_line_description = fields.Char(
        string='Descripción',
        compute='_compute_first_line_info',
        store=True,
    )
    first_line_vendor_id = fields.Many2one(
        'res.partner',
        string='Proveedor',
        compute='_compute_first_line_info',
        store=True,
    )
    has_product_lines = fields.Boolean(
        string='Tiene Productos',
        compute='_compute_has_product_lines',
        store=True,
    )
    warehouse_id = fields.Many2one(
        'compras.warehouse',
        string='Almacén de Recepción',
        required=True,
        default=lambda self: self._default_warehouse_id(),
    )
    movement_ids = fields.One2many(
        'compras.inventory.move',
        'request_id',
        string='Bitácora de Movimientos',
    )
    origin_request_id = fields.Many2one(
        'purchase.request',
        string='Solicitud de origen',
        readonly=True,
        copy=False,
    )
    amount_untaxed = fields.Float(
        string='Subtotal',
        compute='_compute_total_amount',
        store=True,
        digits=(16, 2),
    )
    amount_tax = fields.Float(
        string='Impuestos',
        compute='_compute_total_amount',
        store=True,
        digits=(16, 2),
    )
    total_amount = fields.Float(
        string='Total',
        compute='_compute_total_amount',
        store=True,
        digits=(16, 2),
    )
    state = fields.Selection(
        [
            ('activa', 'Activa'),
            ('inactiva', 'Inactiva'),
            ('autorizada', 'Autorizada'),
            ('recibida', 'Recibida'),
            ('devuelta', 'Devuelta'),
        ],
        string='Estado',
        default='activa',
        required=True,
        tracking=True,
    )
    rejection_reason = fields.Text(string='Motivo de Rechazo', readonly=True)
    return_reason = fields.Text(string='Motivo de Devolución', readonly=True)
    returned_by_id = fields.Many2one('res.users', string='Devuelta por', readonly=True)
    rejected_by_id = fields.Many2one('res.users', string='Rechazado por', readonly=True)
    approved_by_id = fields.Many2one('res.users', string='Aprobado por', readonly=True)
    received_by_id = fields.Many2one('res.users', string='Recibido por', readonly=True)

    @api.model
    def _fetch_banxico_fix_rate(self):
        now = time.monotonic()
        if _BANXICO_CACHE['rate'] and (now - _BANXICO_CACHE['ts']) < _BANXICO_CACHE_TTL:
            return _BANXICO_CACHE['rate']
        try:
            response = requests.get(_BANXICO_FIX_URL, timeout=5)
            response.raise_for_status()
            root = ET.fromstring(response.content)
            value_elem = root.find(f'.//{_BANXICO_CB_VALUE_TAG}')
            if value_elem is not None and value_elem.text:
                rate = round(float(value_elem.text.strip()), 4)
                if rate > 0:
                    _BANXICO_CACHE['ts'] = now
                    _BANXICO_CACHE['rate'] = rate
                    return rate
        except Exception as exc:
            _logger.warning('No se pudo obtener el tipo de cambio FIX desde Banxico: %s', exc)
        return _BANXICO_CACHE['rate'] or 0.0

    @api.model
    def _get_usd_exchange_rate(self, company=None, date=None):
        banxico_rate = self._fetch_banxico_fix_rate()
        if banxico_rate:
            return banxico_rate
        company = company or self.env.company
        currency_model = self.env['res.currency'].sudo().with_context(active_test=False)
        usd_currency = currency_model.search([('name', '=', 'USD')], limit=1)
        if not usd_currency:
            return 0.0
        mxn_currency = currency_model.search([('name', '=', 'MXN')], limit=1) or company.currency_id
        if not mxn_currency or usd_currency == mxn_currency:
            return 1.0
        rate = self.env['res.currency']._get_conversion_rate(
            usd_currency,
            mxn_currency,
            company=company,
            date=date or fields.Date.context_today(self),
        )
        return round(rate, 4)

    def _default_usd_exchange_rate(self):
        return self._get_usd_exchange_rate(company=self.env.company)

    @api.onchange('company_id')
    def _onchange_company_id_usd_exchange_rate(self):
        for record in self:
            if not record._origin:
                record.usd_exchange_rate = record._get_usd_exchange_rate(company=record.company_id)

    def _with_allowed_request_companies_context(self):
        user = self.env.user
        if (
            user.has_group('Warehouse_Management.group_compras_encargado')
            or user.has_group('Warehouse_Management.group_compras_almacenista')
        ):
            allowed_ids = user._get_company_ids() or self.env.companies.ids
            if allowed_ids:
                return self.with_context(allowed_company_ids=allowed_ids)
        return self

    @api.model
    def _selection_allowed_companies(self):
        user = self.env.user
        if user.has_group('base.group_system'):
            companies = self.env['res.company'].sudo().search([], order='name')
        else:
            companies = user.company_ids.sudo().sorted('name')
            if not companies:
                companies = self.env.company.sudo()
        return [(str(company.id), company.display_name) for company in companies]

    @api.depends('company_id')
    def _compute_company_selector(self):
        for rec in self:
            rec.company_selector = str(rec.company_id.id) if rec.company_id else False

    def _inverse_company_selector(self):
        company_model = self.env['res.company'].sudo()
        for rec in self:
            if rec.company_selector:
                rec.company_id = company_model.browse(int(rec.company_selector))
            else:
                rec.company_id = False

    @api.onchange('company_selector')
    def _onchange_company_selector(self):
        company_model = self.env['res.company'].sudo()
        for rec in self:
            rec.company_id = (
                company_model.browse(int(rec.company_selector))
                if rec.company_selector
                else False
            )
            if rec.company_id and not rec._origin:
                rec.usd_exchange_rate = rec._get_usd_exchange_rate(company=rec.company_id)

    @api.model
    @api.readonly
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        return super(
            PurchaseRequest,
            self._with_allowed_request_companies_context(),
        ).web_search_read(
            domain,
            specification,
            offset=offset,
            limit=limit,
            order=order,
            count_limit=count_limit,
        )

    @api.readonly
    def web_read(self, specification):
        return super(
            PurchaseRequest,
            self._with_allowed_request_companies_context(),
        ).web_read(specification)

    @api.model
    @api.readonly
    def web_read_group(self, domain, fields, groupby, limit=None, offset=0, orderby=False, lazy=True):
        return super(
            PurchaseRequest,
            self._with_allowed_request_companies_context(),
        ).web_read_group(
            domain,
            fields,
            groupby,
            limit=limit,
            offset=offset,
            orderby=orderby,
            lazy=lazy,
        )

    def web_save(self, vals, specification, next_id=None):
        return super(
            PurchaseRequest,
            self._with_allowed_request_companies_context(),
        ).web_save(vals, specification, next_id=next_id)

    def onchange(self, values, field_names, fields_spec):
        return super(
            PurchaseRequest,
            self._with_allowed_request_companies_context(),
        ).onchange(values, field_names, fields_spec)

    def _default_warehouse_id(self):
        warehouse_model = self.env['compras.warehouse'].sudo()
        warehouse = warehouse_model.search([
            ('company_id', '=', self.env.company.id),
            ('is_main', '=', True),
        ], limit=1)
        if not warehouse:
            warehouse = warehouse_model.create({
                'name': 'Almacén Principal',
                'code': 'MAIN',
                'company_id': self.env.company.id,
                'is_main': True,
            })
        return warehouse.id

    @api.depends('line_ids.line_type')
    def _compute_has_product_lines(self):
        for record in self:
            record.has_product_lines = any(
                line.line_type != 'servicio' for line in record.line_ids
            )

    @api.depends('line_ids.description', 'line_ids.vendor_id')
    def _compute_first_line_info(self):
        for record in self:
            first_line = record.line_ids[:1]
            record.first_line_description = first_line.description if first_line else False
            record.first_line_vendor_id = first_line.vendor_id if first_line else False

    @api.depends('line_ids.subtotal', 'line_ids.tax_amount')
    def _compute_total_amount(self):
        for record in self:
            record.amount_untaxed = sum(record.line_ids.mapped('subtotal'))
            record.amount_tax = sum(record.line_ids.mapped('tax_amount'))
            record.total_amount = record.amount_untaxed + record.amount_tax

    def _prepare_product_vals_from_line(self, line):
        legacy_tmpl = line.product_id.product_tmpl_id if line.product_id else False
        vendor = line.vendor_id or (legacy_tmpl.seller_ids[:1].partner_id if legacy_tmpl and legacy_tmpl.seller_ids else False)
        taxes = line.tax_ids.ids or (legacy_tmpl.taxes_id.ids if legacy_tmpl else [])
        unit = line.unit_id or (legacy_tmpl.uom_id if legacy_tmpl else False)
        return {
            'name': line.description or (legacy_tmpl.name if legacy_tmpl else _('Producto sin nombre')),
            'company_id': self.company_id.id,
            'unit_id': unit.id if unit else False,
            'description': line.description or (legacy_tmpl.description_purchase if legacy_tmpl else ''),
            'brand_id': line.brand_id.id if line.brand_id else False,
            'model_name': line.model_name or '',
            'vendor_id': vendor.id if vendor else False,
            'unit_price': line.unit_price or (legacy_tmpl.list_price if legacy_tmpl else 0.0),
            'tax_ids': [(6, 0, taxes)],
        }

    def _get_or_create_product_from_line(self, line):
        if line.warehouse_product_id:
            return line.warehouse_product_id
        product = self.env['compras.product'].create(self._prepare_product_vals_from_line(line))
        line.warehouse_product_id = product.id
        return product

    def _auto_init(self):
        if column_exists(self.env.cr, self._table, 'supervisor_id'):
            self.env.cr.execute("SELECT 1 FROM pg_constraint constraint_record JOIN pg_class referenced_table ON referenced_table.oid = constraint_record.confrelid WHERE constraint_record.conrelid = 'purchase_request'::regclass AND constraint_record.conname = 'purchase_request_supervisor_id_fkey' AND referenced_table.relname = 'res_users'")
            if self.env.cr.fetchone():
                self.env.cr.execute('ALTER TABLE purchase_request DROP CONSTRAINT IF EXISTS purchase_request_supervisor_id_fkey')
                self.env.cr.execute("UPDATE purchase_request pr SET supervisor_id = (SELECT he.id FROM hr_employee he WHERE he.user_id = pr.supervisor_id AND he.company_id = pr.company_id LIMIT 1) WHERE pr.supervisor_id IS NOT NULL")

        # Migrate old values of authorizer_id from res.users ids to hr.employee ids.
        if column_exists(self.env.cr, self._table, 'authorizer_id'):
            self.env.cr.execute("""
                UPDATE purchase_request pr
                   SET authorizer_id = he.id
                  FROM hr_employee he
                 WHERE pr.authorizer_id IS NOT NULL
                   AND he.user_id = pr.authorizer_id
            """)
            self.env.cr.execute("""
                UPDATE purchase_request pr
                   SET authorizer_id = NULL
                 WHERE pr.authorizer_id IS NOT NULL
                   AND NOT EXISTS (
                       SELECT 1
                         FROM hr_employee he
                        WHERE he.id = pr.authorizer_id
                   )
            """)
        return super()._auto_init()

    @api.model_create_multi
    def create(self, vals_list):
        self = self._with_allowed_request_companies_context()
        for vals in vals_list:
            if vals.get('name', _('Nuevo')) == _('Nuevo'):
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('purchase.request') or _('Nuevo')
                )
            if not vals.get('usd_exchange_rate'):
                company = (
                    self.env['res.company'].browse(vals['company_id'])
                    if vals.get('company_id')
                    else self.env.company
                )
                vals['usd_exchange_rate'] = self._get_usd_exchange_rate(company=company)
        return super().create(vals_list)

    def action_approve(self):
        self.ensure_one()
        if self.state != 'activa':
            raise ValidationError(_('Solo se pueden aprobar solicitudes en estado Activa.'))
        if not self.line_ids:
            raise ValidationError(_('Debes agregar al menos un producto o servicio a la solicitud.'))
        return {
            'name': _('Aprobar Orden de Compra'),
            'type': 'ir.actions.act_window',
            'res_model': 'purchase.approval.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def _approve_with_comments(self, decision_comments=False):
        self = self._with_allowed_request_companies_context()
        self.ensure_one()
        if self.state != 'activa':
            raise ValidationError(_('Solo se pueden aprobar solicitudes en estado Activa.'))
        if not self.line_ids:
            raise ValidationError(_('Debes agregar al menos un producto o servicio a la solicitud.'))

        for line in self.line_ids.filtered(lambda l: l.line_type != 'servicio'):
            self._get_or_create_product_from_line(line)

        cleaned_comments = decision_comments.strip() if decision_comments else False
        self.write({
            'state': 'autorizada',
            'approved_by_id': self.env.user.id,
            'decision_comments': cleaned_comments,
            'decision_comment_user_id': self.env.user.id if cleaned_comments else False,
            'decision_comment_date': fields.Datetime.now() if cleaned_comments else False,
        })

    def action_reject(self):
        self.ensure_one()
        if self.state != 'activa':
            raise ValidationError(_('Solo se pueden rechazar solicitudes en estado Activa.'))
        return {
            'name': _('Motivo de Rechazo'),
            'type': 'ir.actions.act_window',
            'res_model': 'purchase.rejection.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_request_id': self.id},
        }

    def action_receive(self):
        self.ensure_one()
        if self.state != 'autorizada':
            raise ValidationError(_('Solo se pueden marcar como recibidas las solicitudes Autorizadas.'))
        if not self.has_product_lines:
            self.write({
                'state': 'recibida',
                'received_by_id': self.env.user.id,
            })
            return True
        return {
            'name': _('Checklist de Recepción'),
            'type': 'ir.actions.act_window',
            'res_model': 'purchase.receipt.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_request_id': self.id,
            },
        }

    def action_print_purchase_order(self):
        self.ensure_one()
        return self.env.ref(
            'Warehouse_Management.action_report_purchase_order'
        ).report_action(self)

    @api.model
    def get_purchase_order_report_text(self, value):
        if not value:
            return ''
        normalized = unicodedata.normalize('NFKD', str(value))
        return ''.join(char for char in normalized if not unicodedata.combining(char))

    def get_purchase_order_company_name(self):
        self.ensure_one()
        company_name = self.company_id.get_carta_laboral_name()
        return self.get_purchase_order_report_text(company_name)

    def get_purchase_order_barcode_uri(self):
        self.ensure_one()
        barcode = self.env['ir.actions.report'].barcode(
            'Code128',
            self.name or '',
            width=600,
            height=90,
            humanreadable=False,
            quiet=True,
        )
        return image_data_uri(base64.b64encode(barcode))

    def get_purchase_order_invoice_email(self):
        self.ensure_one()
        return self.env['ir.config_parameter'].sudo().get_param(
            'Warehouse_Management.purchase_order_invoice_email',
            'cuentasporpagarmxl@fruvemex.com',
        )

    def get_purchase_order_currency(self):
        self.ensure_one()
        currency_code = 'USD' if self.currency_type == 'usd' else 'MXN'
        currency = self.env['res.currency'].search([('name', '=', currency_code)], limit=1)
        return currency or self.company_id.currency_id

    def get_purchase_order_amount_in_words(self):
        self.ensure_one()
        amount = round(self.total_amount or 0.0, 2)
        enteros = int(amount)
        centavos = int(round((amount - enteros) * 100))
        if centavos == 100:
            enteros += 1
            centavos = 0

        try:
            from num2words import num2words
            words = num2words(enteros, lang='es')
            if enteros % 10 == 1 and enteros % 100 != 11 and words.endswith('uno'):
                words = f"{words[:-3]}un"
            words = self.get_purchase_order_report_text(words).upper()
            if self.currency_type == 'usd':
                unit = 'DOLAR' if enteros == 1 else 'DOLARES'
                suffix = 'USD'
            else:
                unit = 'PESO' if enteros == 1 else 'PESOS'
                suffix = 'M.N.'
            return f"({words} {unit} {centavos:02d}/100 {suffix})"
        except ImportError:
            currency = self.get_purchase_order_currency()
            amount_text = self.get_purchase_order_report_text(
                currency.with_context(lang='es_MX').amount_to_text(amount)
            ).upper()
            return f"({amount_text})"

    def action_cancel_for_edit(self):
        self = self._with_allowed_request_companies_context()
        for request in self:
            if request.state not in ('autorizada', 'recibida'):
                raise ValidationError(_('Solo se pueden cancelar para edición solicitudes Autorizadas o Recibidas.'))

            if not (
                self.env.user.has_group('Warehouse_Management.group_compras_usuario')
                or self.env.user.has_group('Warehouse_Management.group_compras_encargado')
            ):
                raise AccessError(_('No tienes permisos para cancelar la solicitud para edición.'))

            # Si ya se recibió, anula los movimientos de entrada para recalcular existencia.
            if request.state == 'recibida':
                done_moves = request.movement_ids.filtered(lambda move: move.state == 'done')
                if done_moves:
                    done_moves.action_cancel()

            request.write({
                'state': 'activa',
                'received_by_id': False,
                'approved_by_id': False,
                'decision_comments': False,
                'decision_comment_user_id': False,
                'decision_comment_date': False,
            })

    def action_process_receipt_from_checklist(self, receiver_user=False, warehouse=False, location=False):
        self = self._with_allowed_request_companies_context()
        self.ensure_one()
        if self.state != 'autorizada':
            raise ValidationError(_('Solo se pueden procesar recepciones de solicitudes Autorizadas.'))
        product_lines = self.line_ids.filtered(lambda l: l.line_type != 'servicio')
        if not product_lines:
            raise ValidationError(_('No hay líneas de producto para recibir en esta solicitud.'))

        receiver = receiver_user or self.env.user
        warehouse = warehouse or self.warehouse_id
        if location and location.warehouse_id != warehouse:
            raise ValidationError(_('La locación seleccionada no pertenece al almacén de recepción.'))

        for line in product_lines:
            product = self._get_or_create_product_from_line(line)
            received_qty = line.received_qty or 0
            if received_qty > line.quantity:
                raise ValidationError(_('La cantidad recibida no puede ser mayor a la solicitada.'))

            move_status = line.receipt_status or 'completo'
            inventory_received_qty = 0 if move_status in ('defectuoso', 'faltante') else received_qty
            if inventory_received_qty <= 0:
                continue

            product_vals = {'active': True}
            selected_warehouse = product.inventory_warehouse_id
            if not selected_warehouse:
                selected_warehouse = warehouse
                product_vals['inventory_warehouse_id'] = warehouse.id if warehouse else False
            if (
                location
                and selected_warehouse == warehouse
                and not product.inventory_location_id
            ):
                product_vals.update({
                    'inventory_location_id': location.id,
                    'location': location.name,
                })
            product.write(product_vals)

            move = self.env['compras.inventory.move'].create({
                'company_id': self.company_id.id,
                'destination_company_id': warehouse.company_id.id if warehouse else self.company_id.id,
                'movement_date': fields.Datetime.now(),
                'move_type': 'entrada',
                'product_id': product.id,
                'destination_warehouse_id': warehouse.id if warehouse else False,
                'location_id': location.id if location else False,
                'request_id': self.id,
                'request_line_id': line.id,
                'quantity': line.quantity,
                'quantity_done': inventory_received_qty,
                'receiver_user_id': receiver.id,
                'receiver_name': receiver.name,
                'delivered_by_id': self.env.user.id,
                'signed_by_id': self.env.user.id,
                'destination': location.name if location else (warehouse.name if warehouse else 'Almacén Principal'),
                'status': move_status,
                'notes': line.receipt_notes or self.comments or '',
                'registered_employee_id': self.env.user.employee_id.id,
                'registered_by_id': self.env.user.id,
            })
            move.action_confirm()

        self.write({
            'state': 'recibida',
            'received_by_id': receiver.id,
            'warehouse_id': warehouse.id if warehouse else self.warehouse_id.id,
        })

    def _create_missing_purchase_request(self):
        self.ensure_one()
        missing_lines = []
        for line in self.line_ids.filtered(lambda l: l.line_type != 'servicio'):
            received_qty = 0 if line.receipt_status in ('defectuoso', 'faltante') else (line.received_qty or 0)
            missing_qty = line.quantity - received_qty
            if missing_qty <= 0:
                continue
            missing_lines.append((0, 0, {
                'line_type': line.line_type,
                'product_id': line.product_id.id,
                'warehouse_product_id': line.warehouse_product_id.id,
                'quantity': missing_qty,
                'unit_id': line.unit_id.id,
                'description': line.description,
                'brand_id': line.brand_id.id,
                'model_name': line.model_name,
                'vendor_id': line.vendor_id.id,
                'unit_price': line.unit_price,
                'tax_ids': [(6, 0, line.tax_ids.ids)],
            }))

        if not missing_lines:
            return self.env['purchase.request']

        return self.env['purchase.request'].sudo().create({
            'company_id': self.company_id.id,
            'department_id': self.department_id.id,
            'solicitante_id': self.solicitante_id.id,
            'supervisor_id': self.supervisor_id.id,
            'authorizer_id': self.authorizer_id.id,
            'payment_type': self.payment_type,
            'currency_type': self.currency_type,
            'warehouse_id': self.warehouse_id.id,
                'comments': _('Reposición de faltantes de la solicitud %s') % self.name,
            'origin_request_id': self.id,
            'line_ids': missing_lines,
        })

    def action_return_from_receipt(self, reason):
        self = self._with_allowed_request_companies_context()
        self.ensure_one()
        if self.state != 'autorizada':
            raise ValidationError(_('Solo se pueden devolver solicitudes Autorizadas.'))
        if not (
            self.env.user.has_group('Warehouse_Management.group_compras_almacenista')
            or self.env.user.has_group('Warehouse_Management.group_compras_encargado')
        ):
            raise AccessError(_('No tienes permisos para devolver esta solicitud.'))
        if not reason or not reason.strip():
            raise ValidationError(_('Debes indicar el motivo de la devolución.'))

        self.write({
            'state': 'devuelta',
            'return_reason': reason.strip(),
            'returned_by_id': self.env.user.id,
        })
        self.message_post(body=_('Orden devuelta desde almacén. Motivo: %s') % reason.strip())

    def _is_warehouse_only_user(self):
        user = self.env.user
        return (
            user.has_group('Warehouse_Management.group_compras_almacenista')
            and not user.has_group('Warehouse_Management.group_compras_encargado')
        )

    def _check_warehouse_user_can_edit(self):
        if not self._is_warehouse_only_user():
            return
        locked_requests = self.filtered(lambda request: request.state == 'recibida')
        if locked_requests:
            raise AccessError(_('Los usuarios de almacén no pueden editar solicitudes de compra recibidas.'))

    def write(self, vals):
        self = self._with_allowed_request_companies_context()
        self._check_warehouse_user_can_edit()
        return super().write(vals)

    def unlink(self):
        self._check_warehouse_user_can_edit()
        return super().unlink()
