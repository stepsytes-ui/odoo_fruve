# -*- coding: utf-8 -*-
{
    'name': "Warehouse Fruvemex",

    'summary': "Módulo de solicitudes de compra con flujo de aprobación",

    'description': """
Módulo para gestionar solicitudes de compra con flujo de aprobación:
- usuario_compras crea solicitudes
- encargado_compras aprueba o rechaza
- almacenista_compras marca órdenes como recibidas
    """,

    'author': "NeyiSoek",
    'website': "https://fruvemex.com/es/",
    'category': 'Purchases',
    'version': '18.0.0.1',

    'depends': [
        'base',
        'hr',
        'mail',
        'uom',
        'contacts',
        'web',
        'overtime',
        'product',
        'project',
        'account',
        'employee_modifications',
    ],

    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'security/purchase_request_security_rules.xml',
        'security/warehouse_viewer_rules.xml',
        'data/purchase_request_sequence.xml',
        'data/compras_move_type_data.xml',
        'views/inventory_views.xml',
        'views/compras_product_archive_wizard.xml',
        'views/purchase_request_views.xml',
        'views/purchase_approval_wizard.xml',
        'views/purchase_rejection_wizard.xml',
        'views/purchase_order_config_wizard.xml',
        'report/purchase_order_report.xml',
        'views/purchase_receipt_wizard.xml',
        'views/compras_product_excel_import_wizard.xml',
        'views/compras_product_alert_wizard.xml',
        'views/warehouse_report_wizard.xml',
        'views/warehouse_generate_sample_data.xml',
        'views/purchase_menu.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'Warehouse_Management/static/src/scss/warehouse_theme.scss',
            'Warehouse_Management/static/src/services/compras_purchase_alert_service.js',
            'Warehouse_Management/static/src/webclient/switch_company_menu_patch.js',
        ],
    },

    'demo': [],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}


