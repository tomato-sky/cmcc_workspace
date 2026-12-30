"""移动云盘补领收益: claim pending cloud rewards before they expire.

Reuses the cloud-tasks activity session (cloud:activity) and its
receive() implementation; the Shumei device profile needed for AI豆
rewards is collected once and kept in this module's own state.
"""
from activities.activity_common.base import ActivityError
from activities.cloud_tasks.activity import CloudActivityClient
from activities.cloud_tasks.device import generate_device_profile, valid_device_profile
from features.checkin.client import CheckinError

SPEC = {
    'id': 'cloud-boost', 'title': '移动云盘·补领收益', 'period': 'day', 'auto_kind': 'action',
    'actions': {'action': '补领待领收益'},
    'default_enabled': True, 'start_time': '08:10', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '与移动云盘任务共用云盘会话；空间余量官方接口未公开，暂不展示。',
    'extra_settings': {},
}


class CloudBoostClient:
    def __init__(self, context, *, client_factory=None, device_generator=None):
        self.context = context
        self.client_factory = client_factory
        self.device_generator = device_generator or generate_device_profile
        self.client = None
        self._pending = None

    def _device(self):
        saved = self.context.state_get('cloud-device')
        if valid_device_profile(saved):
            return saved
        return None

    def _ensure_device(self):
        device = self._device()
        if device is None:
            device = self.device_generator(self.context.login_id + ':cloud-boost')
            if not valid_device_profile(device):
                raise ActivityError('采集的云盘设备档案格式无效。', 'DEVICE_CAPTURE_INVALID', 409)
            self.context.state_set('cloud-device', device)
        return device

    def connect(self):
        if self.client_factory is not None:
            self.client = self.client_factory()
        else:
            recover = None
            if self.context.app is not None:
                recover = self.context.app.extensions.get('app_identity_recover')
            self.client = CloudActivityClient(
                self.context.provider, self.context.cache,
                recover=recover, device=self._device())
        return self._connected()

    def _connected(self):
        from contextlib import contextmanager

        @contextmanager
        def manager():
            try:
                with self.client.connect():
                    yield self
            except CheckinError as error:
                raise ActivityError(str(error), error.code, error.status,
                                    uncertain=error.uncertain) from error
        return manager()

    def observe(self):
        try:
            data, signed = self.client.state()
        except CheckinError as error:
            raise ActivityError(str(error), error.code, error.status,
                                uncertain=error.uncertain) from error
        pending = data.get('receiveList') or []
        self._pending = pending
        return {'done': not pending, 'eligible': True,
                'summary': f'待领收益{len(pending)}条' if pending else '无待领收益',
                'fields': {'云盘专属AI豆': data.get('total', '—'),
                           '累计签到': data.get('signCount', '—'),
                           '本月签到': data.get('monthDays', '—'),
                           '今日云盘签到': '已签' if signed else '未签（由云盘任务模块执行）',
                           '待领条数': len(pending)},
                'remaining': len(pending),
                'prizes': [{'name': f"云盘收益 {row.get('cloudNum', '')}".strip(),
                            'status': '待领取'} for row in pending if isinstance(row, dict)]}

    def perform(self, kind, payload, before_submit):
        pending = self._pending
        if pending is None:
            self.observe()
            pending = self._pending or []
        prizes, skipped = [], 0
        for record in pending:
            if not isinstance(record, dict):
                continue
            if record.get('cloudType') in (0, 3) and not getattr(self.client, 'device_id', ''):
                device = self._ensure_device()
                self.client.set_device(device)
            before_submit()
            try:
                self.client.receive(record)
            except CheckinError as error:
                if error.uncertain:
                    raise ActivityError(str(error), error.code, error.status,
                                        uncertain=True) from error
                skipped += 1
                continue
            prizes.append({'name': f"云盘收益 {record.get('cloudNum', '')}".strip(),
                           'status': '已补领', 'amount': record.get('cloudNum'),
                           'unit': 'AI豆', 'category': 'beans'})
        observation = self.observe()
        message = f'已补领{len(prizes)}条云盘收益' if prizes else '无可补领的云盘收益'
        if skipped:
            message += f'，{skipped}条官方拒绝/未到期已跳过'
        return {'done': observation['done'], 'message': message,
                'prizes': prizes, 'observation': observation}


def make_client(context):
    return CloudBoostClient(context)
