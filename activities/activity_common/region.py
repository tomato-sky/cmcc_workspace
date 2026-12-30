"""Region scoping for province-limited activities.

Account region comes from the shared APP login profile
(``provinceCode``/``cityCode``, China Mobile internal codes such as
Beijing 911, Fujian 591, Henan 371, Liaoning 211, Guizhou 851).
When the profile has no region, the activity page lets the user pick
one manually; the choice is stored per activity + account and only
ever narrows which accounts the scheduler runs.
"""
import re

# Confirmed China Mobile province codes (login profile provinceCode).
PROVINCE_NAMES = {
    '911': '北京', '311': '河北', '351': '山西', '211': '辽宁',
    '251': '江苏', '571': '浙江', '551': '安徽', '591': '福建',
    '531': '山东', '371': '河南', '271': '湖北', '731': '湖南',
    '201': '广东', '231': '重庆', '281': '四川', '851': '贵州',
    '791': '江西',
    '931': '甘肃',
}
# Aliases seen in other China Mobile surfaces for the same province.
# The APP login profile and the native-login region use different code
# systems for three-digit-area provinces (Beijing 100 vs 911, Liaoning
# 240 vs 211); four-digit-area provinces agree (Fujian 591, Henan 371,
# Guizhou 851). Accept every observed alias, canonicalise to one code.
PROVINCE_ALIASES = {'100': '911', '010': '911', '101': '911',
                    '0591': '591', '0371': '371', '0851': '851',
                    '240': '211', '241': '211', '024': '211',
                    '200': '201', '250': '251', '230': '231'}
CITY_NAMES = {'596': '漳州', '0596': '漳州', '371': '郑州', '0371': '郑州'}


def normalize_province(value):
    code = str(value or '').strip()
    if code in PROVINCE_ALIASES:
        return PROVINCE_ALIASES[code]
    if re.fullmatch(r'0\d{3}', code):
        code = code[1:]
    return code if re.fullmatch(r'\d{3}', code) else ''


def normalize_city(value):
    code = str(value or '').strip()
    return code if re.fullmatch(r'\d{3,4}', code) else ''


def province_name(code):
    return PROVINCE_NAMES.get(normalize_province(code), '')


def region_options():
    """Manual-select options: confirmed provinces plus an explicit other."""
    options = [{'code': code, 'name': name + '移动'}
               for code, name in sorted(PROVINCE_NAMES.items(),
                                        key=lambda item: item[1])]
    options.append({'code': 'other', 'name': '其他省份'})
    return options


def account_region(account, override=''):
    """Effective region for one account row.

    Returns dict with province_code ('' when unknown, 'other' when the
    user manually marked a non-listed province), city_code, source
    ('manual'|'profile'|'unknown') and display name.
    """
    manual = str(override or '').strip()
    if manual == 'other' or normalize_province(manual):
        code = 'other' if manual == 'other' else normalize_province(manual)
        return {'province_code': code,
                'city_code': normalize_city(account.get('city_code')),
                'source': 'manual',
                'name': '其他省份' if code == 'other'
                        else PROVINCE_NAMES.get(code, code) + '移动'}
    code = normalize_province(account.get('province_code'))
    if code:
        return {'province_code': code,
                'city_code': normalize_city(account.get('city_code')),
                'source': 'profile',
                'name': PROVINCE_NAMES.get(code, '省份' + code) + '移动'}
    return {'province_code': '', 'city_code': normalize_city(account.get('city_code')),
            'source': 'unknown', 'name': '地区未确认'}


def region_applicable(spec_region, region):
    """True/False when known, None when the account region is unknown."""
    if not spec_region:
        return True
    code = region.get('province_code', '')
    if not code:
        return None
    provinces = {normalize_province(p) for p in spec_region.get('provinces', ())}
    if provinces and code not in provinces:
        return False
    cities = {normalize_city(c) for c in spec_region.get('cities', ())}
    if cities:
        city = normalize_city(region.get('city_code'))
        if not city:
            return None
        # City codes may carry a leading zero (0596 vs 596).
        if city not in cities and city.lstrip('0') not in {
                c.lstrip('0') for c in cities}:
            return False
    return True
