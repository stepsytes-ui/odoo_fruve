# -*- coding: utf-8 -*-
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import logging
import pytz

from odoo import models, fields, api

try:
    from zk import ZK
except ImportError:
    ZK = None

_logger = logging.getLogger(__name__)

DEFAULT_BACKWARD_ADJUSTMENT_SERIALS = ('AEWU174160316',)
DEFAULT_DEVICE_TIMEZONE = 'America/Tijuana'
TIME_SYNC_TOLERANCE_SECONDS = 60
TCP_CHECK_TIMEOUT_SECONDS = 2
TCP_SYNC_TIMEOUT_SECONDS = 3


def _tcp_get_device_time(ip_address, port, password, timeout=TCP_CHECK_TIMEOUT_SECONDS):
    """Consulta la hora actual del checador vía TCP/IP (pyzk) sin tocar el ORM."""
    if ZK is None:
        return None, 'La librería pyzk (zk) no está instalada en el servidor.'
    conn = None
    try:
        zk = ZK(
            ip_address,
            port=port or 4370,
            timeout=timeout,
            password=password or 0,
            force_udp=False,
            ommit_ping=True,
        )
        conn = zk.connect()
        device_dt = conn.get_time()
        return device_dt, None
    except Exception as exc:
        return None, str(exc)
    finally:
        if conn:
            try:
                conn.disconnect()
            except Exception:
                pass


def _tcp_set_device_time(ip_address, port, password, target_dt, timeout=TCP_SYNC_TIMEOUT_SECONDS):
    """Configura la hora del checador vía TCP/IP (pyzk) sin tocar el ORM."""
    if ZK is None:
        return False, None, 'La librería pyzk (zk) no está instalada en el servidor.'
    conn = None
    try:
        zk = ZK(
            ip_address,
            port=port or 4370,
            timeout=timeout,
            password=password or 0,
            force_udp=False,
            ommit_ping=True,
        )
        conn = zk.connect()
        conn.set_time(target_dt)
        confirmed_dt = conn.get_time()
        return True, confirmed_dt, None
    except Exception as exc:
        return False, None, str(exc)
    finally:
        if conn:
            try:
                conn.disconnect()
            except Exception:
                pass


def _format_time_diff(diff_seconds):
    """Formatea la diferencia en segundos como +HH:MM:SS o +Nd HHh."""
    sign = '+' if diff_seconds >= 0 else '-'
    abs_sec = int(abs(diff_seconds))
    if abs_sec >= 86400:
        days = abs_sec // 86400
        hours = (abs_sec % 86400) // 3600
        return f"{sign}{days}d {hours:02d}h"
    hours, rem = divmod(abs_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}"


class ZkTecoDevice(models.Model):

    _name = 'zkteco.device'
    _description = 'Checadores de cada sucursal'
    _sql_constraints = [
        ('serial_number_uniq', 'unique(serial_number)',
         'El número de serie del dispositivo debe ser único.')
    ]

    name = fields.Char(
        string='Nombre del checador',
        required=True,
        help='Este es el ID (S/N) que el dispositivo envial al servidor.'
    )

    serial_number = fields.Char(
        string='Número de serie (Device ID)',
        required=True,
        help="Este es el ID (S/N) que el dispositivio envía al servidor."
    )

    company_id = fields.Many2one(
        'res.company',
        string='Compañia',
        required=True,
        default=lambda self: self.env.company,
        help="Compañia a la que pertenece este dispositivo."
    )

    location = fields.Char(
        string='Ubicacion',
        help="Campo opcional para describir la ubicación física."
    )

    ip_address = fields.Char(
        string='Dirección IP',
        help='IP o host del checador para consultar y configurar su hora directamente (puerto TCP 4370).'
    )

    port = fields.Integer(
        string='Puerto TCP',
        default=4370,
        help='Puerto TCP del checador ZKTeco (por defecto 4370).'
    )

    comm_password = fields.Integer(
        string='Clave Comunicación',
        default=0,
        help='Contraseña de comunicación del checador (por defecto 0).'
    )

    device_time = fields.Char(
        string='Hora en Checador',
        readonly=True,
        help='Última fecha y hora leída directamente del checador.'
    )

    expected_time = fields.Char(
        string='Hora Empresa',
        compute='_compute_expected_time',
        help='Hora actual según la zona horaria configurada en la empresa.'
    )

    time_diff_display = fields.Char(
        string='Diferencia',
        readonly=True,
        help='Diferencia entre la hora del checador y la hora de la empresa.'
    )

    time_sync_status = fields.Selection(
        selection=[
            ('unknown', 'Sin consultar'),
            ('synced', 'Sincronizado'),
            ('out_of_sync', 'Hora diferente'),
            ('unreachable', 'Sin conexión'),
            ('no_ip', 'Solo ADMS'),
        ],
        string='Estado Hora',
        default='unknown',
        readonly=True,
    )

    last_time_check = fields.Datetime(
        string='Última Consulta',
        readonly=True,
    )

    last_time_sync = fields.Datetime(
        string='Última Sincronización',
        readonly=True,
    )

    last_sync_message = fields.Char(
        string='Detalle Sincronización',
        readonly=True,
    )

    last_adms_seen = fields.Datetime(
        string='Última Conexión ADMS',
        readonly=True,
    )

    command_queue_ids = fields.One2many(
        'zkteco.command.queue',
        'device_id',
        string='Comandos ADMS',
    )

    time_adjustment_enabled = fields.Boolean(
        string='Ajustar hora del checador',
        help='Activa la corrección de una hora para las checadas recibidas de este dispositivo.'
    )

    time_adjustment_direction = fields.Selection(
        selection=[
            ('backward', 'Atrasar una hora'),
            ('forward', 'Adelantar una hora'),
        ],
        string='Ajuste de hora',
        default='backward',
        required=True,
        help='Sentido de la corrección aplicada al timestamp enviado por el checador.'
    )

    @api.depends('company_id', 'company_id.timezone')
    def _compute_expected_time(self):
        for device in self:
            expected_dt = device._get_expected_local_datetime()
            device.expected_time = expected_dt.strftime('%Y-%m-%d %H:%M:%S')

    def _get_company_timezone(self):
        self.ensure_one()
        tz_name = (self.company_id and self.company_id.timezone) or DEFAULT_DEVICE_TIMEZONE
        try:
            return pytz.timezone(tz_name)
        except pytz.UnknownTimeZoneError:
            return pytz.timezone(DEFAULT_DEVICE_TIMEZONE)

    def _get_expected_local_datetime(self):
        self.ensure_one()
        tz = self._get_company_timezone()
        return datetime.now(pytz.utc).astimezone(tz).replace(tzinfo=None)

    def _get_adms_timezone_offset_str(self):
        self.ensure_one()
        tz = self._get_company_timezone()
        offset = datetime.now(pytz.utc).astimezone(tz).utcoffset()
        total_minutes = int(offset.total_seconds() // 60) if offset else 0
        hours, minutes = divmod(abs(total_minutes), 60)
        sign = '-' if total_minutes < 0 else ''
        if minutes:
            return f"{sign}{hours}:{minutes:02d}"
        return f"{sign}{hours}"

    def action_check_device_time(self):
        """Consulta la hora actual de los checadores seleccionados vía TCP/IP."""
        now_utc = fields.Datetime.now()
        devices_without_ip = self.filtered(lambda d: not d.ip_address)
        if devices_without_ip:
            devices_without_ip.write({
                'time_sync_status': 'no_ip',
                'last_time_check': now_utc,
                'last_sync_message': 'Sin IP configurada; sincronización por ADMS.',
            })

        devices_with_ip = self.filtered('ip_address')
        if not devices_with_ip:
            return True

        tasks = [
            (device.id, device.ip_address.strip(), device.port or 4370, device.comm_password or 0)
            for device in devices_with_ip
        ]
        results = {}
        max_workers = min(8, len(tasks))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(_tcp_get_device_time, ip, port, pwd): dev_id
                for dev_id, ip, port, pwd in tasks
            }
            for future, dev_id in futures.items():
                try:
                    results[dev_id] = future.result()
                except Exception as exc:
                    results[dev_id] = (None, str(exc))

        for device in devices_with_ip:
            device_dt, err = results.get(device.id, (None, 'Error desconocido'))
            if err or not device_dt:
                device.write({
                    'time_sync_status': 'unreachable',
                    'last_time_check': now_utc,
                    'last_sync_message': f'Error TCP: {err}',
                })
                continue

            expected_dt = device._get_expected_local_datetime()
            diff_seconds = (device_dt - expected_dt).total_seconds()
            is_synced = abs(diff_seconds) <= TIME_SYNC_TOLERANCE_SECONDS
            device.write({
                'device_time': device_dt.strftime('%Y-%m-%d %H:%M:%S'),
                'time_diff_display': _format_time_diff(diff_seconds),
                'time_sync_status': 'synced' if is_synced else 'out_of_sync',
                'last_time_check': now_utc,
                'last_sync_message': 'Hora correcta.' if is_synced else 'Hora desfasada respecto a la empresa.',
            })
        return True

    def action_sync_device_time(self):
        """Configura la hora correcta de la empresa en el checador (TCP + cola ADMS)."""
        now_utc = fields.Datetime.now()
        CommandQueue = self.env['zkteco.command.queue'].sudo()

        for device in self:
            CommandQueue.enqueue_set_time(device)

        devices_without_ip = self.filtered(lambda d: not d.ip_address)
        if devices_without_ip:
            devices_without_ip.write({
                'time_sync_status': 'no_ip',
                'last_time_sync': now_utc,
                'last_sync_message': 'Comando ADMS SET OPTIONS DateTime encolado.',
            })

        devices_with_ip = self.filtered('ip_address')
        if not devices_with_ip:
            return True

        tasks = [
            (
                device.id,
                device.ip_address.strip(),
                device.port or 4370,
                device.comm_password or 0,
                device._get_expected_local_datetime(),
            )
            for device in devices_with_ip
        ]
        results = {}
        max_workers = min(8, len(tasks))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {
                executor.submit(_tcp_set_device_time, ip, port, pwd, target_dt): dev_id
                for dev_id, ip, port, pwd, target_dt in tasks
            }
            for future, dev_id in futures.items():
                try:
                    results[dev_id] = future.result()
                except Exception as exc:
                    results[dev_id] = (False, None, str(exc))

        for device in devices_with_ip:
            ok, confirmed_dt, err = results.get(device.id, (False, None, 'Error desconocido'))
            if ok and confirmed_dt:
                expected_dt = device._get_expected_local_datetime()
                diff_seconds = (confirmed_dt - expected_dt).total_seconds()
                device.write({
                    'device_time': confirmed_dt.strftime('%Y-%m-%d %H:%M:%S'),
                    'time_diff_display': _format_time_diff(diff_seconds),
                    'time_sync_status': 'synced',
                    'last_time_check': now_utc,
                    'last_time_sync': now_utc,
                    'last_sync_message': 'Hora configurada por TCP y comando ADMS encolado.',
                })
            else:
                device.write({
                    'time_sync_status': 'unreachable',
                    'last_sync_message': f'Error TCP al sincronizar: {err}. Comando ADMS encolado.',
                })
        return True

    @api.model
    def _cron_sync_devices_time(self):
        """Cron cada 20 minutos: envía comando de sincronización de hora a todos los checadores."""
        devices = self.sudo().search([])
        if not devices:
            return True
        _logger.info("Ejecutando sincronización automática de hora para %s checador(es).", len(devices))
        devices.action_sync_device_time()
        return True

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('serial_number') in DEFAULT_BACKWARD_ADJUSTMENT_SERIALS:
                vals.setdefault('time_adjustment_enabled', True)
                vals.setdefault('time_adjustment_direction', 'backward')
        return super().create(vals_list)

    @api.model
    def configure_default_time_adjustments(self):
        devices = self.sudo().search([
            ('serial_number', 'in', DEFAULT_BACKWARD_ADJUSTMENT_SERIALS),
        ])
        if devices:
            devices.write({
                'time_adjustment_enabled': True,
                'time_adjustment_direction': 'backward',
            })
        return True
