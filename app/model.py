"""Предметная модель каталога, очереди и плана просмотра."""
import hashlib
import hmac
import re
import secrets
import unicodedata

ROUNDS = 600_000


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def integer(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise Problem(f'{label} — целое число от {low} до {high}.')
    return value


def line(value, low, high, label):
    if not isinstance(value, str):
        raise Problem(f'Заполните поле «{label}».')
    value = unicodedata.normalize('NFC', value.strip())
    if not low <= len(value) <= high or not value.isprintable():
        raise Problem(f'Поле «{label}» должно содержать от {low} до {high} печатных символов.')
    return value


def credentials(payload):
    name = line(payload.get('name'), 2, 32, 'Имя')
    password = payload.get('password')
    if not isinstance(password, str) or not 8 <= len(password) <= 128:
        raise Problem('Введите пароль длиной от 8 до 128 символов.')
    return name, password


def digest(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), ROUNDS).hex()


def register(data, payload):
    name, password = credentials(payload)
    key = name.casefold()
    if key in data['users']:
        raise Problem('Это имя уже занято. Войдите в профиль или выберите другое имя.', 409)
    salt = secrets.token_hex(16)
    data['users'][key] = dict(name=name, salt=salt, password_hash=digest(password, salt),
                              titles=[], queue=[], budget=90, revision=0)
    return key


def login(data, payload):
    name, password = credentials(payload)
    user = data['users'].get(name.casefold())
    candidate = digest(password, user['salt'] if user else '00' * 16)
    if not user or not hmac.compare_digest(candidate, user['password_hash']):
        raise Problem('Проверьте имя и пароль. Войти не удалось.', 401)
    return name.casefold()


def title_fields(payload):
    kind = payload.get('kind')
    if kind not in ('film', 'series'):
        raise Problem('Выберите тип: фильм или сериал.')
    return dict(title=line(payload.get('title'), 1, 120, 'Название'), kind=kind,
                year=integer(payload.get('year'), 1888, 2199, 'Год выпуска'),
                minutes=integer(payload.get('minutes'), 1, 1440, 'Длительность в минутах'),
                episodes=integer(payload.get('episodes'), 1, 10000, 'Количество серий') if kind == 'series' else 1)


def catalog(data, user):
    return data['catalog'] + (user['titles'] if user else [])


def info(item):
    return dict(item, duration_minutes=item['minutes'] * item['episodes'],
                average_episode_minutes=item['minutes'] if item['kind'] == 'series' else None)


def plan(queue, titles, budget):
    remaining = integer(budget, 1, 1440, 'Свободное время в минутах')
    slots = []
    for entry in queue:
        item = titles[entry['id']]
        count = min(item['episodes'] - entry['watched'], remaining // item['minutes'])
        if count:
            cost = count * item['minutes']
            slots.append(dict(id=item['id'], first=entry['watched'] + 1,
                              last=entry['watched'] + count, minutes=cost))
            remaining -= cost
        if not remaining:
            break
    return dict(slots=slots, used=budget - remaining, left=remaining, budget=budget)


def state(data, user):
    items = catalog(data, user)
    view = dict(catalog=[info(i) for i in items], name=None, queue=[], revision=0, budget=90, plan=None)
    if user:
        titles = {i['id']: i for i in items}
        view.update(name=user['name'], queue=user['queue'], revision=user['revision'],
                    budget=user['budget'], plan=plan(user['queue'], titles, user['budget']))
    return view


def change(data, user, action, payload):
    if type(payload.get('revision')) is not int or payload['revision'] != user['revision']:
        raise Problem('Очередь изменилась в другой вкладке. Данные обновлены. Повторите действие.', 409)
    items = catalog(data, user)
    titles = {i['id']: i for i in items}
    queue = user['queue']
    if action == 'create':
        fields = title_fields(payload)
        if any(i['title'].casefold() == fields['title'].casefold() and
               (i['year'], i['kind']) == (fields['year'], fields['kind']) for i in items):
            raise Problem('Такое название с этим годом и типом уже есть в каталоге.')
        key = secrets.token_hex(12)
        user['titles'].append(dict(id=key, **fields))
        queue.append(dict(id=key, watched=0))
    elif action == 'plan':
        user['budget'] = integer(payload.get('budget'), 1, 1440, 'Свободное время в минутах')
    else:
        key = payload.get('id')
        if not isinstance(key, str) or key not in titles:
            raise Problem('Название не найдено в вашем каталоге.', 404)
        entry = next((e for e in queue if e['id'] == key), None)
        if action == 'add':
            if entry:
                raise Problem('Это название уже в вашей очереди.', 409)
            queue.append(dict(id=key, watched=0))
        elif not entry:
            raise Problem('В очереди нет этого названия.', 404)
        elif action == 'remove':
            queue.remove(entry)
        elif action == 'progress':
            entry['watched'] = integer(payload.get('watched'), 0, titles[key]['episodes'], 'Просмотрено')
        elif action == 'move':
            step = payload.get('step')
            if type(step) is not int or step not in (-1, 1):
                raise Problem('Выберите перемещение на одну позицию.')
            active = [e for e in queue if e['watched'] < titles[e['id']]['episodes']]
            if entry not in active:
                raise Problem('Название уже просмотрено.')
            pos = active.index(entry) + step
            if not 0 <= pos < len(active):
                raise Problem('Название уже находится на краю очереди.')
            a, b = queue.index(entry), queue.index(active[pos])
            queue[a], queue[b] = queue[b], queue[a]
        else:
            raise Problem('Действие не найдено.', 404)
    user['revision'] += 1


def validate(data):
    """Полная проверка связей до любой записи поверх существующего документа."""
    def require(condition):
        if not condition:
            raise ValueError('invalid record')
    def ids(items):
        require(isinstance(items, list))
        keys = set()
        for item in items:
            key = item['id']
            require(isinstance(key, str) and re.fullmatch(r'[a-z0-9-]{1,48}', key) and key not in keys)
            fields = title_fields(item)
            require(all(item[k] == v for k, v in fields.items()) and type(item['episodes']) is int)
            keys.add(key)
        return keys
    require(type(data['version']) is int and data['version'] == 1)
    shared = ids(data['catalog'])
    require(isinstance(data['users'], dict))
    for key, user in data['users'].items():
        require(line(user['name'], 2, 32, 'Имя').casefold() == key)
        require(re.fullmatch('[0-9a-f]{32}', user['salt']) and re.fullmatch('[0-9a-f]{64}', user['password_hash']))
        require(not shared.intersection(ids(user['titles'])))
        integer(user['budget'], 1, 1440, 'Свободное время')
        require(type(user['revision']) is int and user['revision'] >= 0 and isinstance(user['queue'], list))
        counts = {i['id']: i['episodes'] for i in catalog(data, user)}
        seen = set()
        for row in user['queue']:
            key = row['id']
            require(key in counts and key not in seen)
            seen.add(key)
            integer(row['watched'], 0, counts[key], 'Просмотрено')
