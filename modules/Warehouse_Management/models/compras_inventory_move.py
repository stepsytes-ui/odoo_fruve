from odoo import SUPERUSER_ID, api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class ComprasEquipmentNumber(models.Model):
    _name = 'compras.equipment.number'
    _description = '# de equipo'
    _order = 'name'

    name = fields.Char(string='# de equipo', required=True)

    _sql_constraints = [
        ('compras_equipment_number_name_unique', 'unique(name)', 'El # de equipo ya existe.'),
    ]


class ComprasProcessProduct(models.Model):
    _name = 'compras.process.product'
    _description = 'Producto a procesar'
    _order = 'name'

    name = fields.Char(string='Producto a procesar', required=True)

    _sql_constraints = [
        ('compras_process_product_name_unique', 'unique(name)', 'El producto a procesar ya existe.'),
    ]


class ComprasInventoryMove(models.Model):
    _name = 'compras.inventory.move'
    _description = 'Bitácora de Movimientos de Almacén'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'movement_date desc, id desc'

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
    destination_company_id = fields.Many2one(
        'res.company',
        string='Empresa Destino',
        default=lambda self: self.env.company,
        tracking=True,
    )
    origin_company_id = fields.Many2one(
        'res.company',
        string='Empresa Origen',
        readonly=True,
        tracking=True,
    )
    origin_warehouse_id = fields.Many2one(
        'compras.warehouse',
        string='Almacén Origen',
        readonly=True,
        tracking=True,
    )
    destination_company_selector = fields.Selection(
        selection='_selection_destination_companies',
        string='Empresa Destino',
        compute='_compute_destination_company_selector',
        inverse='_inverse_destination_company_selector',
    )
    movement_date = fields.Datetime(
        string='Fecha de Movimiento',
        required=True,
        default=fields.Datetime.now,
        tracking=True,
    )
    move_type = fields.Selection(
        [
            ('inicial', 'Inventario inicial'),
            ('entrada', 'Entrada'),
            ('salida', 'Salida'),
            ('eliminacion', 'Eliminación'),
            ('transferencia', 'Transferencia'),
        ],
        string='Tipo de Movimiento',
        default='inicial',
        required=True,
        tracking=True,
    )
    product_id = fields.Many2one('compras.product', string='Producto', required=True, tracking=True)
    unit_id = fields.Many2one('uom.uom', string='Unidad', related='product_id.unit_id', store=True, readonly=True)
    source_warehouse_id = fields.Many2one(
        'compras.warehouse',
        string='Almacén Origen',
        domain="[('id', 'in', available_source_warehouse_ids)]",
    )
    available_source_warehouse_ids = fields.Many2many(
        'compras.warehouse',
        compute='_compute_available_source_warehouse_ids',
        string='Almacenes disponibles para el producto',
    )
    destination_warehouse_id = fields.Many2one(
        'compras.warehouse',
        string='Almacén Destino',
        domain="[('company_id', '=', destination_company_id)]",
    )
    area_id = fields.Many2one('hr.area', string='Área', domain="[('department_id.company_id', '=', company_id)]")
    requesting_employee_id = fields.Many2one(
        'hr.employee',
        string='Empleado solicitante',
        domain="[('company_id', '=', company_id), ('active', '=', True)]",
        tracking=True,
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
    equipment_id = fields.Many2one('compras.equipment.number', string='# de equipo')
    product_to_process_id = fields.Many2one(
        'compras.process.product',
        string='Producto a procesar',
    )
    location_id = fields.Many2one(
        'compras.warehouse.location',
        string='Locación',
        domain="[('id', 'in', available_location_ids)]",
    )
    available_location_ids = fields.Many2many(
        'compras.warehouse.location',
        compute='_compute_available_location_ids',
        string='Locaciones disponibles para el almacén y producto',
    )
    
    request_id = fields.Many2one('purchase.request', string='Orden de Compra', readonly=True)
    request_line_id = fields.Many2one('purchase.request.line', string='Línea de Orden', readonly=True)
    purchase_unit_price = fields.Float(
        string='Costo Unitario',
        compute='_compute_purchase_unit_price',
        readonly=True,
        digits=(16, 2),
    )
    purchase_received_cost = fields.Float(
        string='Costo sin Impuestos',
        compute='_compute_purchase_received_cost',
        readonly=True,
        digits=(16, 2),
    )
    purchase_tax_cost = fields.Float(
        string='Impuestos',
        compute='_compute_purchase_received_cost',
        readonly=True,
        digits=(16, 2),
    )
    purchase_total_cost = fields.Float(
        string='Total con Impuestos',
        compute='_compute_purchase_received_cost',
        readonly=True,
        digits=(16, 2),
    )
    quantity = fields.Float(string='Cantidad', required=True, default=1.0, tracking=True)
    quantity_done = fields.Float(string='Cantidad Real', required=True, default=1.0, tracking=True)
    previous_qty = fields.Float(string='Existencia Antes', readonly=True)
    new_qty = fields.Float(string='Existencia Después', readonly=True)
    receiver_user_id = fields.Many2one('res.users', string='Recibió')
    receiver_name = fields.Char(string='Recibido por / Entregado a')
    delivered_by_id = fields.Many2one('res.users', string='Entregado por', default=lambda self: self.env.user)
    signed_by_id = fields.Many2one('res.users', string='Firma Lógica', default=lambda self: self.env.user)
    destination = fields.Char(string='Destino / Ubicación')
    status = fields.Selection(
        [
            ('completo', 'Completo'),
            ('incompleto', 'Incompleto'),
            ('defectuoso', 'Defectuoso'),
            ('faltante', 'Con Faltante'),
            ('entregado', 'Entregado'),
            ('transferido', 'Transferido'),
        ],
        string='Estado del Movimiento',
        default='entregado',
        tracking=True,
    )
    notes = fields.Text(string='Observaciones')
    registered_by_id = fields.Many2one(
        'res.users',
        string='Registrado por',
        default=lambda self: self.env.user,
        readonly=True,
    )
    registered_employee_id = fields.Many2one(
        'hr.employee',
        string='Registrado por',
        default=lambda self: self.env.user.employee_id,
        domain="[('company_id', '=', company_id), ('active', '=', True)]",
    )
    state = fields.Selection(
        [
            ('draft', 'Borrador'),
            ('done', 'Confirmado'),
            ('cancelled', 'Cancelado'),
        ],
        string='Estado',
        default='draft',
        tracking=True,
    )

    @api.depends('request_line_id.unit_price', 'product_id.unit_price')
    def _compute_purchase_unit_price(self):
        for rec in self:
            rec_sudo = rec.sudo()
            rec.purchase_unit_price = (
                rec_sudo.request_line_id.unit_price
                if rec_sudo.request_line_id
                else rec_sudo.product_id.unit_price
            )

    @api.depends(
        'request_line_id.unit_price',
        'request_line_id.tax_ids',
        'request_line_id.request_id.company_id',
        'request_line_id.vendor_id',
        'quantity_done',
    )
    def _compute_purchase_received_cost(self):
        for rec in self:
            base_cost = rec.purchase_unit_price * rec.quantity_done
            tax_cost = 0.0
            total_cost = base_cost
            line = rec.sudo().request_line_id
            if line:
                company = line.request_id.company_id or rec.company_id or self.env.company
                tax_result = line.tax_ids.with_company(company).compute_all(
                    rec.purchase_unit_price,
                    currency=company.currency_id,
                    quantity=rec.quantity_done,
                    partner=line.vendor_id,
                )
                base_cost = tax_result.get('total_excluded', base_cost)
                total_cost = tax_result.get('total_included', base_cost)
                tax_cost = total_cost - base_cost

            rec.purchase_received_cost = base_cost
            rec.purchase_tax_cost = tax_cost
            rec.purchase_total_cost = total_cost

    def _with_allowed_move_companies_context(self):
        user = self.env.user
        if (
            user.has_group('Warehouse_Management.group_compras_almacenista')
            or user.has_group('Warehouse_Management.group_compras_encargado')
        ):
            allowed_ids = user._get_company_ids() or self.env.companies.ids
            if allowed_ids:
                return self.with_context(allowed_company_ids=allowed_ids)
        return self

    @api.model
    @api.readonly
    def web_search_read(self, domain, specification, offset=0, limit=None, order=None, count_limit=None):
        return super(
            ComprasInventoryMove,
            self._with_allowed_move_companies_context(),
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
            ComprasInventoryMove,
            self._with_allowed_move_companies_context(),
        ).web_read(specification)

    @api.model
    @api.readonly
    def web_read_group(self, domain, fields, groupby, limit=None, offset=0, orderby=False, lazy=True):
        return super(
            ComprasInventoryMove,
            self._with_allowed_move_companies_context(),
        ).web_read_group(
            domain,
            fields,
            groupby,
            limit=limit,
            offset=offset,
            orderby=orderby,
            lazy=lazy,
        )

    @api.model
    def _register_hook(self):
        result = super()._register_hook()
        env = api.Environment(self._cr, SUPERUSER_ID, {})
        move_rule = env.ref('Warehouse_Management.compras_inventory_move_company_rule', raise_if_not_found=False)
        if move_rule:
            move_rule.write({
                'domain_force': (
                    "[(1, '=', 1)] if (user.has_group('Warehouse_Management.group_compras_almacenista') "
                    "or user.has_group('Warehouse_Management.group_compras_encargado')) "
                    "else ['|', '|', ('company_id', 'in', company_ids), "
                    "('source_warehouse_id.company_id', 'in', company_ids), "
                    "('destination_warehouse_id.company_id', 'in', company_ids)]"
                ),
                'global': True,
            })
        return result

    @api.model
    def _selection_destination_companies(self):
        companies = self.env['res.company'].sudo().search([], order='name')
        return [(str(company.id), company.display_name) for company in companies]

    @api.depends('destination_company_id')
    def _compute_destination_company_selector(self):
        for rec in self:
            rec.destination_company_selector = str(rec.destination_company_id.id) if rec.destination_company_id else False

    def _inverse_destination_company_selector(self):
        company_model = self.env['res.company'].sudo()
        for rec in self:
            if rec.destination_company_selector:
                rec.destination_company_id = company_model.browse(int(rec.destination_company_selector))
            else:
                rec.destination_company_id = False

    def _get_stock_warehouse_for_move(self):
        self.ensure_one()
        if self.move_type in ('entrada', 'inicial'):
            return self.destination_warehouse_id
        if self.move_type in ('salida', 'eliminacion', 'transferencia'):
            return self.source_warehouse_id
        return False

    def _get_location_warehouse_for_move(self):
        self.ensure_one()
        if self.move_type in ('entrada', 'inicial'):
            return self.destination_warehouse_id or self.source_warehouse_id
        return self.source_warehouse_id

    def _get_product_qty_in_warehouse(self, product, warehouse):
        if not product or not warehouse:
            return 0.0
        inventory_line = self.env['compras.warehouse.inventory'].sudo().search([
            ('warehouse_id', '=', warehouse.id),
            ('product_id', '=', product.id),
        ], limit=1)
        return inventory_line.quantity if inventory_line else 0.0

    def _get_available_product_ids_for_selected_warehouses(self):
        self.ensure_one()
        warehouse_ids = [
            warehouse_id
            for warehouse_id in [self.source_warehouse_id.id, self.destination_warehouse_id.id]
            if warehouse_id
        ]
        if not warehouse_ids:
            return []

        inventory_lines = self.env['compras.warehouse.inventory'].sudo().search([
            ('warehouse_id', 'in', list(set(warehouse_ids))),
            ('quantity', '>', 0),
        ])
        return inventory_lines.mapped('product_id').ids

    def _get_warehouse_ids_with_product_stock(self, product):
        if not product:
            return []
        inventory_lines = self.env['compras.warehouse.inventory'].sudo().search([
            ('product_id', '=', product.id),
            ('quantity', '>', 0),
        ])
        return inventory_lines.mapped('warehouse_id').ids

    @api.depends('product_id', 'move_type', 'company_id')
    def _compute_available_source_warehouse_ids(self):
        warehouse_model = self.env['compras.warehouse'].sudo()
        for rec in self:
            company_domain = [('company_id', '=', rec.company_id.id)] if rec.company_id else []
            if rec.product_id and rec.move_type != 'inicial':
                warehouse_ids = rec._get_warehouse_ids_with_product_stock(rec.product_id)
                domain = company_domain + [('id', 'in', warehouse_ids)]
                rec.available_source_warehouse_ids = warehouse_model.search(domain)
            else:
                rec.available_source_warehouse_ids = warehouse_model.search(company_domain) if company_domain else warehouse_model.search([])

    @api.depends('move_type', 'product_id', 'source_warehouse_id', 'destination_warehouse_id')
    def _compute_available_location_ids(self):
        location_model = self.env['compras.warehouse.location'].sudo()
        for rec in self:
            location_warehouse = rec._get_location_warehouse_for_move()
            if not location_warehouse:
                rec.available_location_ids = location_model
                continue
            domain = [('warehouse_id', '=', location_warehouse.id)]
            if rec.product_id and rec.move_type in ('salida', 'eliminacion', 'transferencia'):
                available_location_ids = rec._get_available_location_ids_for_product_source_warehouse()
                domain.append(('id', 'in', available_location_ids))
            rec.available_location_ids = location_model.search(domain)

    def _get_available_location_ids_for_product_source_warehouse(self):
        self.ensure_one()
        if not self.source_warehouse_id or not self.product_id:
            return []

        warehouse_id = self.source_warehouse_id.id
        product_id = self.product_id.id

        incoming_moves = self.env['compras.inventory.move'].sudo().read_group(
            domain=[
                ('state', '=', 'done'),
                ('move_type', 'in', ['entrada', 'inicial']),
                ('destination_warehouse_id', '=', warehouse_id),
                ('product_id', '=', product_id),
                ('location_id', '!=', False),
            ],
            fields=['location_id', 'quantity_done:sum'],
            groupby=['location_id'],
            lazy=False,
        )
        outgoing_moves = self.env['compras.inventory.move'].sudo().read_group(
            domain=[
                ('state', '=', 'done'),
                ('move_type', 'in', ['salida', 'eliminacion', 'transferencia']),
                ('source_warehouse_id', '=', warehouse_id),
                ('product_id', '=', product_id),
                ('location_id', '!=', False),
            ],
            fields=['location_id', 'quantity_done:sum'],
            groupby=['location_id'],
            lazy=False,
        )

        qty_by_location = {}
        for item in incoming_moves:
            if item.get('location_id'):
                location_id = item['location_id'][0]
                qty_by_location[location_id] = qty_by_location.get(location_id, 0.0) + (item.get('quantity_done', 0.0) or 0.0)
        for item in outgoing_moves:
            if item.get('location_id'):
                location_id = item['location_id'][0]
                qty_by_location[location_id] = qty_by_location.get(location_id, 0.0) - (item.get('quantity_done', 0.0) or 0.0)

        return [location_id for location_id, qty in qty_by_location.items() if qty > 0]

    def _is_intercompany_transfer(self):
        self.ensure_one()
        return (
            self.move_type in ('salida', 'transferencia')
            and self.destination_warehouse_id
            and self.destination_warehouse_id.company_id != self.company_id
        )

    def _prepare_destination_product_vals(self, destination_company):
        self.ensure_one()
        product = self.product_id
        return {
            'name': product.name,
            'code': product.code,
            'serial': product.serial,
            'manufacturer': product.manufacturer,
            'classification': product.classification,
            'category_id': product.category_id.id,
            'subcategory_id': product.subcategory_id.id,
            'subcategory_2': product.subcategory_2,
            'location': product.location,
            'expiration_date': product.expiration_date,
            'repair_line_id': product.repair_line_id.id,
            'company_id': destination_company.id,
            'unit_id': product.unit_id.id,
            'description': product.description,
            'brand_id': product.brand_id.id,
            'model_name': product.model_name,
            'is_unique_object': product.is_unique_object,
            'qty_process': product.qty_process,
            'total_equipment': product.total_equipment,
            'frequency_use_days': product.frequency_use_days,
            'lead_time_days': product.lead_time_days,
            'purchase_type': product.purchase_type,
            'vendor_id': product.vendor_id.id,
            'unit_price': product.unit_price,
            'currency_id': product.currency_id.id or destination_company.currency_id.id,
            'min_qty': product.min_qty,
            'tax_ids': [(6, 0, product.tax_ids.ids)],
            'active': product.active,
        }

    def _get_or_create_destination_product(self):
        self.ensure_one()
        destination_company = self.destination_warehouse_id.company_id
        product_model = self.env['compras.product'].sudo().with_context(
            allowed_company_ids=[self.company_id.id, destination_company.id],
        )
        destination_product = product_model.search([
            ('company_id', '=', destination_company.id),
            ('code', '=', self.product_id.code),
        ], limit=1)
        if destination_product:
            return destination_product
        return product_model.create(self._prepare_destination_product_vals(destination_company))

    def _create_intercompany_destination_move(self):
        self.ensure_one()
        destination_company = self.destination_warehouse_id.company_id
        destination_product = self._get_or_create_destination_product()
        move_model = self.env['compras.inventory.move'].sudo().with_context(
            allowed_company_ids=[self.company_id.id, destination_company.id],
        )
        destination_move = move_model.create({
            'company_id': destination_company.id,
            'destination_company_id': destination_company.id,
            'origin_company_id': self.company_id.id,
            'origin_warehouse_id': self.source_warehouse_id.id,
            'movement_date': self.movement_date,
            'move_type': 'entrada',
            'product_id': destination_product.id,
            'source_warehouse_id': False,
            'destination_warehouse_id': self.destination_warehouse_id.id,
            'location_id': self.location_id.id if self.location_id and self.location_id.warehouse_id == self.destination_warehouse_id else False,
            'quantity': self.quantity,
            'quantity_done': self.quantity_done,
            'receiver_user_id': self.receiver_user_id.id,
            'receiver_name': self.receiver_name or self.delivered_by_id.name,
            'delivered_by_id': self.delivered_by_id.id,
            'signed_by_id': self.signed_by_id.id,
            'destination': self.location_id.name if self.location_id else self.destination_warehouse_id.name,
            'status': 'transferido',
            'notes': _('Entrada automática generada por transferencia interempresa desde %(source_company)s (%(folio)s).') % {
                'source_company': self.company_id.display_name,
                'folio': self.name,
            },
            'registered_employee_id': self.registered_employee_id.id or self.env.user.employee_id.id,
            'registered_by_id': self.env.user.id,
        })
        destination_move.action_confirm()

    @api.onchange('move_type')
    def _onchange_move_type(self):
        if self.move_type == 'entrada':
            self.status = 'completo'
        elif self.move_type in ('salida', 'eliminacion'):
            self.status = 'entregado'
            self.destination_company_id = False
            self.destination_company_selector = False
            self.destination_warehouse_id = False
        elif self.move_type == 'transferencia':
            self.status = 'transferido'
        if self.move_type not in ('salida', 'transferencia') and self.company_id:
            self.destination_company_id = self.company_id

    @api.onchange('quantity')
    def _onchange_quantity(self):
        for rec in self:
            if not rec.request_line_id:
                rec.quantity_done = rec.quantity or 0.0

            warehouse = rec._get_stock_warehouse_for_move()
            moved_qty = rec.quantity_done or rec.quantity or 0.0
            if not rec.product_id or not warehouse:
                rec.previous_qty = 0.0
                rec.new_qty = 0.0
                continue

            previous_qty = rec._get_product_qty_in_warehouse(rec.product_id, warehouse)
            if rec.move_type in ('entrada', 'inicial'):
                rec.previous_qty = previous_qty
                rec.new_qty = previous_qty + moved_qty
            elif rec.move_type in ('salida', 'eliminacion', 'transferencia'):
                rec.previous_qty = previous_qty
                rec.new_qty = previous_qty - moved_qty
            else:
                rec.previous_qty = previous_qty
                rec.new_qty = previous_qty

    @api.onchange('company_id')
    def _onchange_company_id(self):
        for rec in self:
            if rec.source_warehouse_id and rec.source_warehouse_id.company_id != rec.company_id:
                rec.source_warehouse_id = False
            if rec.area_id and rec.area_id.department_id.company_id != rec.company_id:
                rec.area_id = False
            if rec.project_id and rec.project_id.company_id and rec.project_id.company_id != rec.company_id:
                rec.project_id = False
            if rec.move_type != 'transferencia' or not rec.destination_company_id:
                rec.destination_company_id = rec.company_id

    @api.onchange('destination_company_selector')
    def _onchange_destination_company_selector(self):
        company_model = self.env['res.company'].sudo()
        for rec in self:
            rec.destination_company_id = (
                company_model.browse(int(rec.destination_company_selector))
                if rec.destination_company_selector else False
            )

    @api.onchange('destination_company_id')
    def _onchange_destination_company_id(self):
        for rec in self:
            if rec.destination_warehouse_id and rec.destination_warehouse_id.company_id != rec.destination_company_id:
                rec.destination_warehouse_id = False

    @api.onchange('move_type', 'product_id', 'source_warehouse_id', 'destination_warehouse_id', 'quantity', 'quantity_done')
    def _onchange_move_preview_quantities(self):
        for rec in self:
            warehouse = rec._get_stock_warehouse_for_move()
            moved_qty = rec.quantity_done or rec.quantity or 0.0
            if not rec.product_id or not warehouse:
                rec.previous_qty = 0.0
                rec.new_qty = 0.0
                continue

            previous_qty = rec._get_product_qty_in_warehouse(rec.product_id, warehouse)
            if rec.move_type in ('entrada', 'inicial'):
                rec.new_qty = previous_qty + moved_qty
            elif rec.move_type in ('salida', 'eliminacion', 'transferencia'):
                rec.new_qty = previous_qty - moved_qty
            else:
                rec.new_qty = previous_qty
            rec.previous_qty = previous_qty

    @api.onchange('move_type', 'company_id', 'source_warehouse_id', 'destination_company_id', 'destination_warehouse_id', 'product_id')
    def _onchange_destination_warehouse_id(self):
        area_domain_by_record = [('id', '=', False)]
        destination_warehouse_domain_by_record = [('id', '=', False)]
        product_domain_by_record = [('id', '=', False)]
        for rec in self:
            area_company = rec.company_id
            area_domain = [('id', '=', False)]
            destination_warehouse_domain = [('id', '=', False)]
            product_domain = [('id', '=', False)]
            if area_company:
                area_domain = [('department_id.company_id', '=', area_company.id)]

            if rec.destination_company_id:
                destination_warehouse_domain = [('company_id', '=', rec.destination_company_id.id)]
                if rec.move_type == 'transferencia' and rec.source_warehouse_id:
                    destination_warehouse_domain.append(('id', '!=', rec.source_warehouse_id.id))

            company_for_products = rec.company_id or rec.destination_company_id
            if company_for_products:
                product_domain = [('company_id', '=', company_for_products.id)]

            # En inventario inicial, el producto debe poder elegirse sin depender del
            # stock existente en el almacén. El stock real se toma del almacén
            # seleccionado al calcular existencias anteriores y posteriores.
            if rec.move_type == 'inicial':
                product_domain = [('company_id', '=', company_for_products.id)] if company_for_products else [('id', '=', False)]
            else:
                available_product_ids = rec._get_available_product_ids_for_selected_warehouses()
                if available_product_ids and (rec.source_warehouse_id or rec.destination_warehouse_id):
                    product_domain = [('id', 'in', available_product_ids)]

            area_domain_by_record = area_domain
            destination_warehouse_domain_by_record = destination_warehouse_domain
            product_domain_by_record = product_domain

            # La empresa destino debe seguir al almacén destino elegido (el
            # widget permite escoger almacenes de cualquier empresa), en vez de
            # descartar la selección del usuario por no coincidir con el valor
            # previo de la empresa destino.
            if rec.destination_warehouse_id and rec.destination_warehouse_id.company_id != rec.destination_company_id:
                rec.destination_company_id = rec.destination_warehouse_id.company_id
            if rec.area_id and rec.area_id.department_id.company_id != area_company:
                rec.area_id = False
            if rec.location_id and rec.location_id not in rec.available_location_ids:
                rec.location_id = False
            if (
                rec.product_id
                and rec.move_type != 'inicial'
                and (rec.source_warehouse_id or rec.destination_warehouse_id)
                and available_product_ids
                and rec.product_id.id not in available_product_ids
            ):
                rec.product_id = False

        return {
            'domain': {
                'area_id': area_domain_by_record,
                'destination_warehouse_id': destination_warehouse_domain_by_record,
                'product_id': product_domain_by_record,
            }
        }

    @api.constrains('company_id', 'move_type', 'source_warehouse_id', 'destination_company_id', 'destination_warehouse_id', 'area_id', 'project_id', 'location_id')
    def _check_destination_consistency(self):
        for rec in self:
            location_warehouse = rec._get_location_warehouse_for_move()
            if rec.area_id and rec.area_id.department_id.company_id != rec.company_id:
                raise ValidationError(_('El área debe pertenecer a la empresa seleccionada.'))
            if rec.project_id and rec.project_id.company_id != rec.company_id:
                raise ValidationError(_('El proyecto debe pertenecer a la empresa seleccionada.'))
            if rec.location_id and not location_warehouse:
                raise ValidationError(_('Debes seleccionar un almacén antes de elegir una locación.'))
            if rec.location_id and location_warehouse and rec.location_id.warehouse_id != location_warehouse:
                raise ValidationError(_('La locación debe pertenecer al almacén correspondiente al movimiento.'))
            if (
                rec.destination_warehouse_id
                and rec.destination_company_id
                and rec.destination_warehouse_id.company_id != rec.destination_company_id
            ):
                raise ValidationError(_('El almacén destino debe pertenecer a la empresa destino seleccionada.'))
            if rec.move_type == 'transferencia':
                if not rec.destination_company_id:
                    raise ValidationError(_('Debes indicar la empresa destino para una transferencia.'))
                if not rec.destination_warehouse_id:
                    raise ValidationError(_('Debes indicar el almacén destino para una transferencia.'))
                if rec.source_warehouse_id and rec.destination_warehouse_id == rec.source_warehouse_id:
                    raise ValidationError(_('El almacén destino debe ser distinto del almacén origen para una transferencia.'))

    @api.constrains('quantity', 'quantity_done')
    def _check_quantities(self):
        for rec in self:
            if rec.move_type == 'eliminacion' and not rec.quantity and not rec.quantity_done:
                continue
            if rec.quantity <= 0 or rec.quantity_done <= 0:
                raise ValidationError(_('Las cantidades deben ser mayores a cero.'))
            if rec.request_line_id and rec.quantity_done > rec.quantity:
                raise ValidationError(_('La cantidad real no puede ser mayor a la cantidad esperada.'))
 
    def _sync_destination_company_vals(self, vals):
        # El onchange solo corre en el cliente; se normaliza aquí también para
        # que altas/ediciones desde la lista, scripts o importaciones no dejen
        # la empresa destino desalineada con el almacén destino elegido.
        warehouse_id = vals.get('destination_warehouse_id')
        if warehouse_id:
            warehouse = self.env['compras.warehouse'].browse(warehouse_id)
            if warehouse.exists():
                vals['destination_company_id'] = warehouse.company_id.id
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('move_type') == 'eliminacion':
                employee_name = self.env.user.name
                vals['registered_by_id'] = self.env.user.id
                vals['registered_employee_id'] = self.env.user.employee_id.id
                vals['receiver_name'] = employee_name
                vals['delivered_by_id'] = self.env.user.id
                deletion_notes = _('Baja del inventario al eliminar el producto del consolidado. Responsable: %s.') % employee_name
                if vals.get('notes'):
                    deletion_notes = '%s\n%s' % (deletion_notes, vals['notes'].strip())
                vals['notes'] = deletion_notes
            if vals.get('move_type') == 'inicial':
                warehouse_id = vals.get('destination_warehouse_id') or vals.get('source_warehouse_id')
                if warehouse_id:
                    if not vals.get('source_warehouse_id'):
                        vals['source_warehouse_id'] = warehouse_id
                    if not vals.get('destination_warehouse_id'):
                        vals['destination_warehouse_id'] = warehouse_id
                if vals.get('company_id') and not vals.get('destination_company_id'):
                    vals['destination_company_id'] = vals['company_id']
            self._sync_destination_company_vals(vals)
            if vals.get('name', _('Nuevo')) == _('Nuevo'):
                vals['name'] = self.env['ir.sequence'].next_by_code('compras.inventory.move') or _('Nuevo')
            if not vals.get('request_line_id') and vals.get('quantity') and not vals.get('quantity_done'):
                vals['quantity_done'] = vals['quantity']
        return super().create(vals_list)

    def write(self, vals):
        protected_deletion_fields = {
            'move_type', 'registered_by_id', 'registered_employee_id', 'receiver_name',
            'delivered_by_id', 'signed_by_id', 'notes',
        }
        if protected_deletion_fields.intersection(vals) and any(
            move.move_type == 'eliminacion' for move in self
        ):
            raise UserError(_('No se puede modificar el responsable ni la descripción de un movimiento de eliminación.'))
        if 'quantity' in vals and 'quantity_done' not in vals:
            manual_moves = self.filtered(lambda rec: not rec.request_line_id)
            if manual_moves:
                vals = dict(vals, quantity_done=vals['quantity'])
        if 'destination_warehouse_id' in vals:
            vals = self._sync_destination_company_vals(dict(vals))
        return super().write(vals)

    def unlink(self):
        if any(move.move_type == 'eliminacion' for move in self):
            raise UserError(_('No se pueden eliminar movimientos de eliminación porque forman parte de la bitácora de auditoría.'))
        return super().unlink()
    
    @api.onchange('move_type', 'company_id', 'source_warehouse_id')
    def _onchange_initial_inventory_sync(self):
        """
        Si el tipo de movimiento es inventario inicial, copiamos automaticamente la empresa y almacen de origen hacia los campos de destino.
        """
        for rec in self:
            # Copiamos empresa origen a empresa destino
            if rec.move_type == 'inicial':
                if rec.company_id:
                    rec.destination_company_id = rec.company_id
                    rec.destination_company_selector = str(rec.company_id.id)

            # Copiamos almacen origen a almacen destino.
            if rec.move_type == 'inicial' and rec.source_warehouse_id:
                rec.destination_warehouse_id = rec.source_warehouse_id

    def action_confirm(self):
        for rec in self:
            if rec.state != 'draft':
                continue
            if rec.move_type == 'inicial':
                # En inventario inicial, origen y destino deben quedar alineados.
                if rec.company_id and not rec.destination_company_id:
                    rec.destination_company_id = rec.company_id
                if rec.source_warehouse_id and not rec.destination_warehouse_id:
                    rec.destination_warehouse_id = rec.source_warehouse_id
                elif rec.destination_warehouse_id and not rec.source_warehouse_id:
                    rec.source_warehouse_id = rec.destination_warehouse_id
            stock_warehouse = rec._get_stock_warehouse_for_move()
            if rec.move_type in ('entrada', 'inicial') and not rec.destination_warehouse_id:
                raise ValidationError(_('Debes indicar el almacén destino para una entrada.'))
            if (
                rec.move_type in ('salida', 'transferencia')
                or (rec.move_type == 'eliminacion' and (rec.quantity_done or rec.quantity))
            ) and not rec.source_warehouse_id:
                raise ValidationError(_('Debes indicar el almacén origen para este movimiento.'))
            if rec.move_type == 'transferencia' and not rec.destination_warehouse_id:
                raise ValidationError(_('Debes indicar el almacén destino para una transferencia.'))
            if rec.move_type == 'transferencia' and rec.destination_warehouse_id == rec.source_warehouse_id:
                raise ValidationError(_('El almacén destino debe ser distinto del almacén origen para una transferencia.'))

            previous_qty = rec._get_product_qty_in_warehouse(rec.product_id, stock_warehouse)
            moved_qty = rec.quantity_done or rec.quantity
            is_intercompany_transfer = rec._is_intercompany_transfer()
            if rec.move_type in ('salida', 'eliminacion') and moved_qty > previous_qty:
                raise ValidationError(_('No hay suficiente existencia para dar salida a este producto.'))
            if rec.move_type == 'transferencia' and moved_qty > previous_qty:
                raise ValidationError(_('No hay suficiente existencia para transferir este producto desde el almacén origen.'))
            if is_intercompany_transfer and moved_qty > previous_qty:
                raise ValidationError(_('No hay suficiente existencia para transferir este producto a otra empresa.'))
            if rec.move_type == 'salida' and not rec.area_id:
                raise ValidationError(_('Debes indicar el área a la que se asignará la salida del producto.'))

            if rec.location_id and not rec.destination:
                rec.destination = rec.location_id.name

            if rec.move_type in ('entrada', 'inicial'):
                new_qty = previous_qty + moved_qty
            elif rec.move_type in ('salida', 'eliminacion', 'transferencia') or is_intercompany_transfer:
                new_qty = previous_qty - moved_qty
            else:
                new_qty = previous_qty

            if rec.move_type in ('entrada', 'inicial') and rec.product_id and not rec.product_id.active:
                rec.product_id.sudo().write({'active': True})

            rec.write({
                'previous_qty': previous_qty,
                'new_qty': new_qty,
                'state': 'done',
            })

            if is_intercompany_transfer:
                rec._create_intercompany_destination_move()

    def action_cancel(self):
        self.write({'state': 'cancelled'})
