# -*- coding: utf-8 -*-
{
    'name': "employee_modifications",

    'summary': "Fruvemex requests for employee's module",

    'description': """
Fruvemex requests for employee's module
    """,

    'author': "NeyiSoek",
    'website': "https://fruvemex.com/es/",
    'category': 'Human Resources',
    'version': '18.0.0.6',

    'depends': ['base','hr','hr_attendance', 'hr_holidays_attendance', 'web','zkteco_realtime_connector','overtime','security_view_time_off'],

    'data': [
            'security/hr_read_employees_security.xml',
            'security/hr_holidays_multicompany_rule.xml',
            'security/ir.model.access.csv',
            'data/employee_warning_sequence.xml',
            'data/hr_suspension_sequence.xml',
            'data/hr_incapacity_sequence.xml',
            'data/hr_permission_sequence.xml',
            'data/hr_vacation_sequence.xml',
            'data/employee_resguardo_sequence.xml',
            'data/vacation_renewal_cron.xml',
            'data/periodo_prueba_alert_cron.xml',
            'reports/carta_laboral_report.xml',
            'reports/employee_evaluation_report.xml',
            'views/res_company_views.xml',
            'views/hr_employee_views_inherit.xml',
            'views/employee_expedient.xml', 
            'views/employee_evaluation_views.xml',
            'views/employee_disciplinary.xml',
            'views/employee_attendance_buttons_hide.xml',
            'views/employee_warning_views.xml',
            'views/employee_warning_data.xml',
            'views/employee_documents_views.xml',
            'views/hr_leave_supervisor_field.xml',
            'views/hr_suspension_views.xml',
            'views/hr_incapacity_views.xml',
            'views/hr_permission_views.xml',
            'views/hr_vacation_views.xml',
            'views/employee_resguardo_views.xml',
            'wizard/employee_expedient_wizard_views.xml',
            'wizard/employee_resguardo_wizard_views.xml',
            'wizard/import_curp_rfc_wizard_views.xml',
            'wizard/export_employee_list_wizard_views.xml',
            'wizard/update_alta_baja_wizard_views.xml',
            'wizard/employee_warning_reject_wizard_views.xml',
            'wizard/employee_evaluation_reject_wizard_views.xml',
            'wizard/employee_vacation_advance_wizard_views.xml',
            'wizard/employee_periodo_prueba_wizard_views.xml',
            'views/employee_menus.xml',
            'views/employee_supervisor_views.xml',
            'views/employee_periodo_prueba_views.xml',
        ],
    'demo': [
        'demo/demo.xml',
    ],
    'installable': True,
    'application': False,
    'license': 'LGPL-3',

}
