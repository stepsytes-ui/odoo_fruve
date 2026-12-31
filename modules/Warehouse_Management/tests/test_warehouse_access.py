from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests import TransactionCase, new_test_user
from lxml import etree


class TestWarehouseAccess(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.warehouse = cls.env['compras.warehouse'].create({
            'name': 'Almacén de prueba',
            'code': 'ACCESS-TEST',
            'company_id': cls.company.id,
        })
        cls.employee = cls.env['hr.employee'].create({
            'name': 'Solicitante de prueba',
            'company_id': cls.company.id,
        })
        cls.request = cls.env['purchase.request'].create({
            'company_id': cls.company.id,
            'warehouse_id': cls.warehouse.id,
            'solicitante_id': cls.employee.id,
        })
        cls.product = cls.env['compras.product'].create({
            'name': 'Producto de prueba',
            'company_id': cls.company.id,
        })
        cls.move = cls.env['compras.inventory.move'].create({
            'company_id': cls.company.id,
            'product_id': cls.product.id,
            'request_id': cls.request.id,
            'move_type': 'entrada',
            'destination_warehouse_id': cls.warehouse.id,
        })
        cls.admin = new_test_user(
            cls.env,
            login='warehouse_access_admin',
            groups='base.group_system,Warehouse_Management.group_compras_usuario',
            company_id=cls.company.id,
        )
        cls.warehouse_user = new_test_user(
            cls.env,
            login='warehouse_access_user',
            groups='Warehouse_Management.group_compras_usuario,Warehouse_Management.group_compras_almacenista',
            company_id=cls.company.id,
        )
        cls.purchase_user = new_test_user(
            cls.env,
            login='warehouse_access_purchase',
            groups='Warehouse_Management.group_compras_usuario',
            company_id=cls.company.id,
        )
        cls.purchase_manager = new_test_user(
            cls.env,
            login='warehouse_access_manager',
            groups='Warehouse_Management.group_compras_usuario,Warehouse_Management.group_compras_encargado',
            company_id=cls.company.id,
        )

    def test_purchase_manager_can_create_request_for_another_employee(self):
        request = self.env['purchase.request'].with_user(
            self.purchase_manager
        ).create({
            'company_id': self.company.id,
            'warehouse_id': self.warehouse.id,
            'solicitante_id': self.employee.id,
        })
        self.assertNotEqual(request.solicitante_id.user_id.id, self.purchase_manager.id)
        self.assertEqual(request.company_id, self.company)

    def test_movements_can_read_other_users_request(self):
        for user in (self.admin, self.warehouse_user):
            with self.subTest(user=user.login):
                result = self.env['compras.inventory.move'].with_user(user).web_search_read(
                    [('id', '=', self.move.id)],
                    {'name': {}, 'request_id': {'fields': {'name': {}}}},
                )
                self.assertEqual(result['records'][0]['request_id']['id'], self.request.id)

        with self.assertRaises(AccessError):
            self.request.with_user(self.purchase_user).read(['name'])

    def test_warehouse_user_can_receive_other_users_request(self):
        self.request.with_user(self.warehouse_user).write({'comments': 'Recibida en almacén'})
        with self.assertRaises(AccessError):
            self.request.with_user(self.purchase_user).write({'comments': 'Sin acceso'})

    def test_service_only_request_can_be_received_without_inventory(self):
        product_count = self.env['compras.product'].search_count([])
        move_count = self.env['compras.inventory.move'].search_count([])

        for user in (self.warehouse_user, self.purchase_manager):
            with self.subTest(user=user.login):
                request = self.env['purchase.request'].create({
                    'company_id': self.company.id,
                    'warehouse_id': self.warehouse.id,
                    'solicitante_id': self.employee.id,
                    'line_ids': [(0, 0, {
                        'line_type': 'servicio',
                        'quantity': 1,
                        'unit_id': self.env.ref('uom.product_uom_unit').id,
                        'description': 'Servicio técnico de prueba',
                        'unit_price': 100,
                    })],
                })
                request._approve_with_comments()

                user_request = request.with_user(user)
                self.assertFalse(user_request.has_product_lines)
                self.assertTrue(user_request.action_receive())
                self.assertEqual(user_request.state, 'recibida')
                self.assertEqual(user_request.received_by_id.id, user.id)
                self.assertFalse(user_request.line_ids.warehouse_product_id)

        self.assertEqual(self.env['compras.product'].search_count([]), product_count)
        self.assertEqual(self.env['compras.inventory.move'].search_count([]), move_count)

    def test_purchase_receipt_adds_stock_without_replacing_selected_warehouse(self):
        receiving_warehouse = self.env['compras.warehouse'].create({
            'name': 'Almacén receptor',
            'code': 'RECEIPT-TEST',
            'company_id': self.company.id,
        })
        self.product.inventory_warehouse_id = self.warehouse
        initial_move = self.env['compras.inventory.move'].create({
            'company_id': self.company.id,
            'move_type': 'inicial',
            'product_id': self.product.id,
            'destination_warehouse_id': self.warehouse.id,
            'quantity': 10.0,
            'quantity_done': 10.0,
        })
        initial_move.action_confirm()

        request = self.env['purchase.request'].create({
            'company_id': self.company.id,
            'warehouse_id': receiving_warehouse.id,
            'solicitante_id': self.employee.id,
            'line_ids': [(0, 0, {
                'warehouse_product_id': self.product.id,
                'quantity': 5.0,
                'unit_id': self.env.ref('uom.product_uom_unit').id,
                'description': self.product.name,
                'unit_price': 10.0,
                'received_qty': 5.0,
            })],
        })
        request._approve_with_comments()
        request.action_process_receipt_from_checklist(
            self.env.user,
            receiving_warehouse,
        )

        receipt_move = request.movement_ids
        self.assertEqual(self.product.qty_on_hand, 15.0)
        self.assertEqual(self.product.inventory_warehouse_id, self.warehouse)
        self.assertEqual(self.product.warehouse_qty_on_hand, 10.0)
        self.assertEqual(receipt_move.previous_qty, 0.0)
        self.assertEqual(receipt_move.new_qty, 5.0)
        stock_by_warehouse = dict(
            self.env['compras.warehouse.inventory'].search([
                ('product_id', '=', self.product.id),
                ('warehouse_id', 'in', [self.warehouse.id, receiving_warehouse.id]),
            ]).mapped(
                lambda inventory: (inventory.warehouse_id.id, inventory.quantity)
            )
        )
        self.assertEqual(stock_by_warehouse[self.warehouse.id], 10.0)
        self.assertEqual(stock_by_warehouse[receiving_warehouse.id], 5.0)

        second_request = self.env['purchase.request'].create({
            'company_id': self.company.id,
            'warehouse_id': self.warehouse.id,
            'solicitante_id': self.employee.id,
            'line_ids': [(0, 0, {
                'warehouse_product_id': self.product.id,
                'quantity': 3.0,
                'unit_id': self.env.ref('uom.product_uom_unit').id,
                'description': self.product.name,
                'unit_price': 10.0,
                'received_qty': 3.0,
            })],
        })
        second_request._approve_with_comments()
        second_request.action_process_receipt_from_checklist(
            self.env.user,
            self.warehouse,
        )

        second_receipt_move = second_request.movement_ids
        self.assertEqual(self.product.qty_on_hand, 18.0)
        self.assertEqual(self.product.warehouse_qty_on_hand, 13.0)
        self.assertEqual(second_receipt_move.previous_qty, 10.0)
        self.assertEqual(second_receipt_move.new_qty, 13.0)

    def test_request_access_remains_company_scoped(self):
        other_company = self.env['res.company'].create({'name': 'Otra empresa de prueba'})
        other_warehouse = self.env['compras.warehouse'].create({
            'name': 'Otro almacén',
            'code': 'OTHER-ACCESS',
            'company_id': other_company.id,
        })
        other_employee = self.env['hr.employee'].create({
            'name': 'Otro solicitante',
            'company_id': other_company.id,
        })
        other_request = self.env['purchase.request'].create({
            'company_id': other_company.id,
            'warehouse_id': other_warehouse.id,
            'solicitante_id': other_employee.id,
        })
        for user in (self.admin, self.warehouse_user):
            with self.subTest(user=user.login), self.assertRaises(AccessError):
                other_request.with_user(user).read(['name'])

    def test_warehouse_catalog_creation_and_tools_access(self):
        user = self.warehouse_user
        brand = self.env['product.brand'].with_user(user).create({'name': 'Marca de prueba'})
        self.assertTrue(brand.id)
        material = self.env['compras.packaging.material'].with_user(user).create({
            'name': 'Material de prueba',
        })
        product = self.env['compras.product'].with_user(user).create({
            'name': 'Producto de almacén',
            'code': 'ACCESS-PRODUCT',
            'company_id': self.company.id,
            'brand_id': brand.id,
            'packaging_material_id': material.id,
        })
        warehouse = self.env['compras.warehouse'].with_user(user).create({
            'name': 'Almacén nuevo',
            'code': 'ACCESS-NEW',
            'company_id': self.company.id,
        })
        move = self.env['compras.inventory.move'].with_user(user).create({
            'company_id': self.company.id,
            'product_id': product.id,
            'move_type': 'entrada',
            'destination_warehouse_id': warehouse.id,
        })
        self.assertTrue(move.id)
        wizard = self.env['warehouse.generate.sample.data'].with_user(user).create({})
        self.assertTrue(wizard.id)
        menu = self.env.ref('Warehouse_Management.menu_almacen_generate_data')
        self.assertIn(menu.id, self.env['ir.ui.menu'].with_user(user)._visible_menu_ids())

    def test_warehouse_only_user_cannot_create_purchase_requests(self):
        user = new_test_user(
            self.env,
            login='warehouse_access_only',
            groups='Warehouse_Management.group_compras_almacenista',
            company_id=self.company.id,
        )
        with self.assertRaises(AccessError):
            self.env['purchase.request'].with_user(user).create({
                'company_id': self.company.id,
                'warehouse_id': self.warehouse.id,
                'solicitante_id': self.employee.id,
            })

    def test_viewer_restrictions_override_warehouse_roles(self):
        for groups in (
            'Warehouse_Management.group_almacen_solo_visualizacion',
            'Warehouse_Management.group_almacen_solo_visualizacion,Warehouse_Management.group_compras_encargado',
        ):
            user = new_test_user(
                self.env,
                login='viewer_' + str(len(groups)),
                groups=groups,
                company_id=self.company.id,
            )
            self.assertEqual(self.move.with_user(user).read(['name'])[0]['id'], self.move.id)
            self.assertEqual(self.request.with_user(user).read(['name'])[0]['id'], self.request.id)
            for operation in (
                lambda: self.product.with_user(user).write({'name': 'Modificado'}),
                lambda: self.move.with_user(user).unlink(),
                lambda: self.env['compras.warehouse'].with_user(user).create({
                    'name': 'No permitido', 'code': 'DENIED', 'company_id': self.company.id,
                }),
            ):
                with self.assertRaises(AccessError):
                    operation()

            visible_menus = self.env['ir.ui.menu'].with_user(user)._visible_menu_ids()
            for xmlid in ('menu_almacen_salidas', 'menu_almacen_import_excel',
                          'menu_almacen_reports', 'menu_almacen_generate_data'):
                self.assertIn(self.env.ref('Warehouse_Management.' + xmlid).id, visible_menus)

            sample = self.env['warehouse.generate.sample.data'].with_user(user).create({})
            excel = self.env['compras.product.excel.import.wizard'].with_user(user).create({})
            with self.assertRaises(AccessError):
                sample.action_generate_data()
            with self.assertRaises(AccessError):
                excel.action_import_excel()
            with self.assertRaises(AccessError):
                excel.action_update_inventory_excel()
            self.assertEqual(excel.action_download_template()['type'], 'ir.actions.act_url')
            report = self.env['warehouse.report.wizard'].with_user(user).create({})
            self.assertEqual(report.action_view_report()['type'], 'ir.actions.act_url')

    def test_viewer_can_read_product_alerts(self):
        user = new_test_user(
            self.env,
            login='warehouse_alert_viewer',
            groups='Warehouse_Management.group_almacen_solo_visualizacion',
            company_id=self.company.id,
        )
        self.product.expiration_date = fields.Date.today() + timedelta(days=1)
        action = self.env['compras.product.alert.wizard'].with_user(user).action_open_current_user_wizard()
        wizard = self.env['compras.product.alert.wizard'].with_user(user).browse(action['res_id'])
        self.assertIn(self.product.id, wizard.line_ids.mapped('product_id').ids)

    def test_unique_object_has_no_planning_alerts(self):
        self.product.write({
            'qty_process': 5,
            'total_equipment': 2,
            'frequency_use_days': 10,
            'lead_time_days': 3,
            'expiration_date': fields.Date.today() + timedelta(days=1),
        })
        self.assertGreater(self.product.min_qty, 0)

        self.product.is_unique_object = True

        self.assertEqual(self.product.min_qty, 0)
        self.assertEqual(self.product.reorder_point, 0)
        self.assertEqual(self.product.max_qty, 0)

        action = self.env['compras.product.alert.wizard'].with_user(
            self.warehouse_user
        ).action_open_current_user_wizard()
        self.assertFalse(action)

    def test_viewer_warehouse_views_are_readonly_but_purchase_access_is_preserved(self):
        user = new_test_user(
            self.env,
            login='warehouse_viewer_manager',
            groups='Warehouse_Management.group_almacen_solo_visualizacion,Warehouse_Management.group_compras_encargado',
            company_id=self.company.id,
        )
        view = self.env.ref('Warehouse_Management.purchase_request_view_form')
        model = self.env['purchase.request'].with_user(user)
        warehouse_action = self.env.ref('Warehouse_Management.purchase_request_authorized_action')
        purchase_action = self.env.ref('Warehouse_Management.purchase_request_action')
        warehouse_view = model.get_views([(view.id, 'form')], {'action_id': warehouse_action.id})
        purchase_view = model.get_views([(view.id, 'form')], {'action_id': purchase_action.id})
        warehouse_arch = etree.fromstring(warehouse_view['views']['form']['arch'])
        purchase_arch = etree.fromstring(purchase_view['views']['form']['arch'])
        self.assertEqual(warehouse_arch.get('edit'), '0')
        warehouse_buttons = warehouse_arch.xpath('.//button[@type="object"]')
        self.assertEqual(
            [button.get('name') for button in warehouse_buttons],
            ['action_print_purchase_order'],
        )
        self.assertNotEqual(purchase_arch.get('edit'), '0')
        self.request.with_user(user).write({'comments': 'Edición desde compras'})

    def test_purchase_order_approval_records_optional_comments(self):
        self.request.write({
            'line_ids': [(0, 0, {
                'warehouse_product_id': self.product.id,
                'quantity': 2,
                'unit_id': self.env.ref('uom.product_uom_unit').id,
                'description': 'Producto de prueba para aprobación',
                'unit_price': 10,
            })],
        })
        action = self.request.action_approve()
        self.assertEqual(action['res_model'], 'purchase.approval.wizard')

        wizard = self.env['purchase.approval.wizard'].create({
            'request_id': self.request.id,
            'add_comment': True,
            'decision_comments': '  Autorizar con entrega urgente  ',
        })
        wizard.action_confirm_approval()

        self.assertEqual(self.request.state, 'autorizada')
        self.assertEqual(self.request.decision_comments, 'Autorizar con entrega urgente')
        self.assertEqual(self.request.decision_comment_user_id, self.env.user)
        self.assertTrue(self.request.decision_comment_date)
        report_action = self.request.action_print_purchase_order()
        self.assertEqual(report_action['report_type'], 'qweb-pdf')
        report = self.env.ref('Warehouse_Management.action_report_purchase_order')
        self.assertEqual(report.paperformat_id.orientation, 'Portrait')
        report_html = self.env['ir.actions.report']._render_qweb_html(
            'Warehouse_Management.purchase_order_report',
            self.request.ids,
        )[0]
        self.assertIn(b'ORDEN DE COMPRA', report_html)
        self.assertIn(b'REVISION', report_html)
        self.assertIn(b'Autorizar con entrega urgente', report_html)
        self.assertIn(self.env.user.name.encode(), report_html)
        self.assertIn(b'$ 20.00', report_html)
        self.assertNotIn(b'A$', report_html)
        barcode_uri = self.request.get_purchase_order_barcode_uri()
        self.assertTrue(barcode_uri.startswith('data:image/png;base64,'))
        self.assertIn(b'data:image/png;base64,', report_html)
        self.assertIn(b'font-size: 14px', report_html)

    def test_purchase_request_separates_tax_from_subtotal(self):
        tax = self.env['account.tax'].create({
            'name': 'IVA 8% prueba',
            'amount': 8.0,
            'amount_type': 'percent',
            'type_tax_use': 'purchase',
            'company_id': self.company.id,
        })
        self.request.write({
            'line_ids': [(0, 0, {
                'warehouse_product_id': self.product.id,
                'quantity': 2,
                'unit_id': self.env.ref('uom.product_uom_unit').id,
                'description': 'Producto gravado de prueba',
                'unit_price': 100,
                'tax_ids': [(6, 0, tax.ids)],
            })],
        })

        line = self.request.line_ids
        self.assertAlmostEqual(line.subtotal, 200.0)
        self.assertAlmostEqual(line.tax_amount, 16.0)
        self.assertAlmostEqual(self.request.amount_untaxed, 200.0)
        self.assertAlmostEqual(self.request.amount_tax, 16.0)
        self.assertAlmostEqual(self.request.total_amount, 216.0)

    def test_purchase_order_rejection_records_optional_comments(self):
        wizard = self.env['purchase.rejection.wizard'].create({
            'request_id': self.request.id,
            'rejection_reason': '  Presupuesto no disponible  ',
            'add_comment': True,
            'decision_comments': '  Revisar en el siguiente periodo  ',
        })
        wizard.action_confirm_rejection()

        self.assertEqual(self.request.state, 'inactiva')
        self.assertEqual(self.request.rejection_reason, 'Presupuesto no disponible')
        self.assertEqual(
            self.request.decision_comments,
            'Revisar en el siguiente periodo',
        )
        self.assertEqual(self.request.decision_comment_user_id, self.env.user)
        self.assertTrue(self.request.decision_comment_date)

    def test_purchase_order_invoice_email_is_configurable(self):
        self.env['ir.config_parameter'].sudo().set_param(
            'Warehouse_Management.purchase_order_invoice_email',
            False,
        )
        default_email = self.request.get_purchase_order_invoice_email()
        self.assertEqual(default_email, 'cuentasporpagarmxl@fruvemex.com')

        wizard = self.env['purchase.order.config.wizard'].create({
            'invoice_email': 'Facturas@Fruvemex.com',
        })
        wizard.action_save()

        self.assertEqual(
            self.request.get_purchase_order_invoice_email(),
            'facturas@fruvemex.com',
        )
        admin_menus = self.env['ir.ui.menu'].with_user(
            self.admin
        )._visible_menu_ids()
        self.assertIn(
            self.env.ref('Warehouse_Management.menu_purchase_order_email_config').id,
            admin_menus,
        )
        user_menus = self.env['ir.ui.menu'].with_user(
            self.purchase_user
        )._visible_menu_ids()
        self.assertNotIn(
            self.env.ref('Warehouse_Management.menu_purchase_order_email_config').id,
            user_menus,
        )

    def test_purchase_order_report_text_removes_accents(self):
        text = self.request.get_purchase_order_report_text(
            'México, Bogotá, Supervisión y Núm.'
        )
        self.assertEqual(text, 'Mexico, Bogota, Supervision y Num.')

    def test_purchase_order_uses_company_plant_name(self):
        self.company.carta_laboral_name = (
            'FRUVEMEX MEXICALI S.A DE C.V., PLANTA MEXICALI'
        )
        self.assertEqual(
            self.request.get_purchase_order_company_name(),
            'FRUVEMEX MEXICALI S.A DE C.V., PLANTA MEXICALI',
        )

    def test_warehouse_and_manager_can_view_all_company_movements_with_single_active_company(self):
        other_company = self.env['res.company'].create({'name': 'FRUVEMEX ROSARITO'})
        other_warehouse = self.env['compras.warehouse'].create({
            'name': 'Almacén Rosarito',
            'code': 'ROS-TEST',
            'company_id': other_company.id,
        })
        other_employee = self.env['hr.employee'].create({
            'name': 'Solicitante Rosarito',
            'company_id': other_company.id,
        })
        other_product = self.env['compras.product'].create({
            'name': 'Producto Rosarito',
            'company_id': other_company.id,
            'unit_price': 25.0,
        })
        other_request = self.env['purchase.request'].create({
            'company_id': other_company.id,
            'warehouse_id': other_warehouse.id,
            'solicitante_id': other_employee.id,
        })
        other_line = self.env['purchase.request.line'].create({
            'request_id': other_request.id,
            'product_id': other_product.id,
            'quantity': 2.0,
            'unit_price': 50.0,
        })
        other_move = self.env['compras.inventory.move'].create({
            'company_id': other_company.id,
            'product_id': other_product.id,
            'request_id': other_request.id,
            'request_line_id': other_line.id,
            'move_type': 'entrada',
            'destination_company_id': other_company.id,
            'destination_warehouse_id': other_warehouse.id,
            'quantity': 2.0,
            'quantity_done': 2.0,
        })

        for user in (self.warehouse_user, self.purchase_manager):
            user.sudo().write({
                'company_ids': [(6, 0, [self.company.id, other_company.id])],
                'groups_id': [(4, self.env.ref('base.group_multi_company').id)],
            })
            move_env = self.env['compras.inventory.move'].with_user(user).with_context(
                allowed_company_ids=[self.company.id],
            )
            with self.subTest(user=user.login):
                search_res = move_env.web_search_read(
                    [('id', '=', other_move.id)],
                    {
                        'name': {},
                        'product_id': {'fields': {'display_name': {}}},
                        'request_id': {'fields': {'display_name': {}}},
                        'purchase_unit_price': {},
                        'purchase_total_cost': {},
                    },
                )
                self.assertEqual(len(search_res['records']), 1)
                self.assertEqual(search_res['records'][0]['request_id']['id'], other_request.id)
                self.assertEqual(search_res['records'][0]['purchase_unit_price'], 50.0)

                read_res = move_env.browse(other_move.id).web_read({
                    'name': {},
                    'product_id': {'fields': {'display_name': {}}},
                    'request_id': {'fields': {'display_name': {}}},
                    'purchase_unit_price': {},
                })
                self.assertEqual(read_res[0]['id'], other_move.id)

                with self.assertRaises(AccessError):
                    other_line.with_user(user).with_context(
                        allowed_company_ids=[self.company.id],
                    ).read(['unit_price'])
