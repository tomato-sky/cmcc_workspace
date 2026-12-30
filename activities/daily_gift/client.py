"""日日领好礼 (COC3 canvas 271rrlhlbld, sign task 3157, lottery 18091).

Daily accumulate-sign; from the third cumulative day of the month each
day grants one golden-egg draw. Chances do not carry over, so the draw
runs automatically after signing.
"""
from activities.activity_common.clients import CanvasActivityClient

ENTRY = ('https://dev.coc.10086.cn/coc3/canvas/rightsmarket-h5-canvas/online/'
         '271rrlhlbld?channelCode=P00000131356')

SPEC = {
    'id': 'daily-gift', 'title': '日日领好礼', 'period': 'day',
    'auto_kind': 'action',
    'actions': {'action': '签到+砸金蛋', 'draw': '砸金蛋'},
    'default_enabled': True, 'start_time': '08:05', 'repeatable': True,
    'start_at': None, 'end_at': None,
    'note': '每月累计签到满3天起，每日可砸金蛋1次；未达标时只签到不抽奖。',
    'extra_settings': {'auto_draw': ('bool', True, '自动砸金蛋并领奖')},
}


def make_client(context):
    return CanvasActivityClient(
        context, activity_id=18091, channel='P00000131356', entry=ENTRY,
        referer='271rrlhlbld', sign_task_id=3157,
        page_visit=('P00000131356', '271rrlhlbld'))
