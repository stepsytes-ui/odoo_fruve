# -*- coding: utf-8 -*-
import json
import logging
from urllib.parse import parse_qs
from odoo import http, fields
from odoo.http import request

_logger = logging.getLogger(__name__)

class ZkTecoWebhook(http.Controller):

    def _get_super_env(self):
        try:
            superuser_id = request.env.ref('base.user_admin').id
            return request.env(user=superuser_id)
        except Exception:
            return request.env(user=1)

    @http.route('/iclock/cdata', type='http', auth='none', methods=['POST', 'GET'], csrf=False)
    def handle_zk_notification(self, **post):
        if request.httprequest.method == 'POST':
            
            raw_data = request.httprequest.get_data(as_text=True)
            _logger.info("ZKTeco POST Data Body: %s", raw_data)

            Env = self._get_super_env()
            # -------------------------------------------------------------------
            
            if raw_data:
                log_lines = raw_data.strip().split('\n')
                
                for line in log_lines:
                    if not line or line.startswith('OPLOG'):
                        continue
                        
                    parts = line.split() 
                    
                    if len(parts) >= 4:
                        user_id = parts[0]
                        if len(parts) >= 3:
                            check_date = parts[1]
                            check_time = parts[2]
                        elif len(parts) == 2: 
                            check_date = parts[1].split(' ')[0]
                            check_time = parts[1].split(' ')[1]
                        else:
                             _logger.error("Line format error: Not enough parts in log line: %s", line)
                             continue


                        check_time_str = f"{check_date} {check_time}"
                        
                        try:
                            log_record = Env['zkteco.attendance.log'].create({
                                'device_id': post.get('SN'),
                                'user_id': user_id,
                                'timestamp': check_time_str, 
                                'raw_data': line,
                            })
                            
                            log_record.process_logs()
                            _logger.info("Log created successfully for User ID: %s at %s", user_id, check_time_str)
                        except Exception as e:
                            _logger.error("Error saving/processing log for %s: %s", user_id, str(e))
                            
                return 'OK'
            
            _logger.warning("POST received, but the request body was empty. This might be a final ADMS signal.")
            return 'OK'
        
        elif request.httprequest.method == 'GET':
            _logger.info("ZKTeco Handshake received: %s", post)
            sn = post.get('SN')
            if sn:
                Env = self._get_super_env()
                device = Env['zkteco.device'].sudo().search([('serial_number', '=', sn)], limit=1)
                if device:
                    now_utc = fields.Datetime.now()
                    device.write({'last_adms_seen': now_utc})
                    # Al reconectarse (p.ej. tras corte de luz), encolar sincronización de hora
                    Env['zkteco.command.queue'].sudo().enqueue_set_time(device)
                    tz_offset = device._get_adms_timezone_offset_str()
                    options_body = (
                        f"GET OPTION FROM: {sn}\r\n"
                        "Stamp=9999\r\n"
                        "OpStamp=9999\r\n"
                        "PhotoStamp=9999\r\n"
                        "ErrorDelay=30\r\n"
                        "Delay=10\r\n"
                        "TransTimes=00:00;14:05\r\n"
                        "TransInterval=1\r\n"
                        "TransFlag=TransData AttLog OpLog AttPhoto EnrollUser ChgUser EnrollFP ChgFP UserPic\r\n"
                        f"TimeZone={tz_offset}\r\n"
                        "Realtime=1\r\n"
                        "Encrypt=0\r\n"
                    )
                    return request.make_response(
                        options_body,
                        headers=[('Content-Type', 'text/plain; charset=utf-8')],
                    )

            response_command = "GET ATTLOG" 
            return f"OK\r\n{response_command}\r\n"

    @http.route('/iclock/getrequest', type='http', auth='none', methods=['GET'], csrf=False)
    def handle_zk_getrequest(self, **post):
        sn = post.get('SN')
        if not sn:
            return request.make_response('OK\r\n', headers=[('Content-Type', 'text/plain; charset=utf-8')])

        Env = self._get_super_env()
        device = Env['zkteco.device'].sudo().search([('serial_number', '=', sn)], limit=1)
        if device:
            device.write({'last_adms_seen': fields.Datetime.now()})

        cmd = Env['zkteco.command.queue'].sudo().search([
            ('serial_number', '=', sn),
            ('state', '=', 'pending'),
        ], order='id asc', limit=1)

        if cmd:
            payload = cmd.get_payload_for_delivery()
            cmd.write({
                'state': 'sent',
                'sent_at': fields.Datetime.now(),
            })
            _logger.info("ZKTeco ADMS command sent to SN=%s: %s", sn, payload)
            return request.make_response(
                f"{payload}\r\n",
                headers=[('Content-Type', 'text/plain; charset=utf-8')],
            )

        return request.make_response('OK\r\n', headers=[('Content-Type', 'text/plain; charset=utf-8')])

    @http.route('/iclock/devicecmd', type='http', auth='none', methods=['POST'], csrf=False)
    def handle_zk_devicecmd(self, **post):
        raw_data = request.httprequest.get_data(as_text=True) or ''
        _logger.info("ZKTeco devicecmd received (SN=%s): %s", post.get('SN'), raw_data)

        parsed = parse_qs(raw_data, keep_blank_values=True)
        cmd_id_str = (parsed.get('ID') or [post.get('ID')])[0]
        return_code = (parsed.get('Return') or [post.get('Return') or ''])[0]

        if cmd_id_str and str(cmd_id_str).isdigit():
            Env = self._get_super_env()
            cmd = Env['zkteco.command.queue'].sudo().browse(int(cmd_id_str))
            if cmd.exists():
                now_utc = fields.Datetime.now()
                is_ok = str(return_code) == '0'
                cmd.write({
                    'state': 'done' if is_ok else 'error',
                    'return_code': str(return_code),
                    'response_data': raw_data,
                    'executed_at': now_utc,
                })
                if is_ok and cmd.command_type == 'set_time' and cmd.device_id:
                    expected_dt = cmd.device_id._get_expected_local_datetime()
                    cmd.device_id.write({
                        'device_time': expected_dt.strftime('%Y-%m-%d %H:%M:%S'),
                        'time_diff_display': '00:00:00',
                        'time_sync_status': 'synced',
                        'last_time_check': now_utc,
                        'last_time_sync': now_utc,
                        'last_sync_message': 'Hora confirmada por ADMS (/iclock/devicecmd).',
                    })

        return request.make_response('OK', headers=[('Content-Type', 'text/plain; charset=utf-8')])


class AttendanceReportController(http.Controller):

    @http.route('/attendance/report/preview/<int:wizard_id>', auth='user', type='http', methods=['GET'], csrf=False)
    def preview_attendance_report(self, wizard_id, **kwargs):
        """Renderiza una vista previa HTML del reporte de asistencia sin crear archivos."""
        wizard = request.env['attendance.report.wizard'].browse(wizard_id)
        if not wizard.exists():
            return request.not_found()
        try:
            html_content = wizard._build_preview_html()
        except Exception as e:
            _logger.exception("Error generando vista previa del reporte %s", wizard_id)
            error_html = (
                '<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Error</title>'
                '<style>body{font-family:Arial,sans-serif;padding:40px;color:#c00}</style></head>'
                f'<body><h2>Error al generar la vista previa</h2><pre>{str(e)}</pre></body></html>'
            )
            return request.make_response(
                error_html,
                headers=[('Content-Type', 'text/html; charset=utf-8')],
            )
        return request.make_response(
            html_content,
            headers=[('Content-Type', 'text/html; charset=utf-8')],
        )

    @http.route('/attendance/report/download/<int:wizard_id>', auth='user', type='http', methods=['GET'], csrf=False)
    def download_attendance_report(self, wizard_id, **kwargs):
        """Descarga el Excel del reporte de asistencia directamente sin crear archivos adjuntos."""
        wizard = request.env['attendance.report.wizard'].browse(wizard_id)
        if not wizard.exists():
            return request.not_found()
        try:
            file_bytes, filename = wizard._generate_excel_file()
        except Exception as e:
            _logger.exception("Error generando Excel del reporte %s", wizard_id)
            return request.make_response(
                str(e),
                headers=[('Content-Type', 'text/plain; charset=utf-8')],
            )
        return request.make_response(
            file_bytes,
            headers=[
                ('Content-Type', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                ('Content-Disposition', f'attachment; filename="{filename}"'),
                ('Content-Length', str(len(file_bytes))),
            ],
        )

    @http.route('/attendance/report/save_weekly_observation', auth='user', type='http', methods=['POST'], csrf=False)
    def save_weekly_observation(self, **kwargs):
        """Guarda observación por empleado y semana custom (viernes-jueves)."""
        try:
            payload = json.loads(request.httprequest.get_data(as_text=True) or '{}')
        except Exception:
            payload = {}

        wizard_id = int(payload.get('wizard_id') or 0)
        employee_id = int(payload.get('employee_id') or 0)
        custom_year = int(payload.get('custom_year') or 0)
        custom_week = int(payload.get('custom_week') or 0)
        observation = (payload.get('observation') or '').strip()

        if not wizard_id or not employee_id or not custom_year or not custom_week:
            return request.make_response(
                json.dumps({'ok': False, 'error': 'Parametros incompletos'}),
                headers=[('Content-Type', 'application/json; charset=utf-8')],
                status=400,
            )

        wizard = request.env['attendance.report.wizard'].browse(wizard_id)
        if not wizard.exists():
            return request.make_response(
                json.dumps({'ok': False, 'error': 'Wizard no encontrado'}),
                headers=[('Content-Type', 'application/json; charset=utf-8')],
                status=404,
            )

        employee = request.env['hr.employee'].browse(employee_id)
        if not employee.exists() or employee.company_id != wizard.company_id:
            return request.make_response(
                json.dumps({'ok': False, 'error': 'Empleado invalido para la empresa seleccionada'}),
                headers=[('Content-Type', 'application/json; charset=utf-8')],
                status=400,
            )

        adjustment_model = request.env['attendance.late.weekly.adjustment']
        adjustment = adjustment_model.search([
            ('employee_id', '=', employee_id),
            ('custom_year', '=', custom_year),
            ('custom_week', '=', custom_week),
        ], limit=1)

        if adjustment:
            adjustment.write({'manual_observation': observation})
        else:
            adjustment_model.create({
                'employee_id': employee_id,
                'custom_year': custom_year,
                'custom_week': custom_week,
                'manual_observation': observation,
            })

        return request.make_response(
            json.dumps({'ok': True, 'observation': observation}),
            headers=[('Content-Type', 'application/json; charset=utf-8')],
        )

    @http.route('/attendance/absenteeism/preview/<int:wizard_id>', auth='user', type='http', methods=['GET'], csrf=False)
    def preview_absenteeism_dashboard(self, wizard_id, **kwargs):
        wizard = request.env['attendance.absenteeism.wizard'].browse(wizard_id)
        if not wizard.exists():
            return request.not_found()

        try:
            html_content = wizard._build_preview_html()
        except Exception as error:
            _logger.exception("Error generando vista previa de ausentismo %s", wizard_id)
            error_html = (
                '<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Error</title>'
                '<style>body{font-family:Arial,sans-serif;padding:40px;color:#c00}</style></head>'
                f'<body><h2>Error al generar la vista de ausentismo</h2><pre>{str(error)}</pre></body></html>'
            )
            return request.make_response(
                error_html,
                headers=[('Content-Type', 'text/html; charset=utf-8')],
            )

        return request.make_response(
            html_content,
            headers=[('Content-Type', 'text/html; charset=utf-8')],
        )
