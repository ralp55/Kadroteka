"""Единый переносной документ и транзакции с атомарной заменой файла."""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import tempfile
import threading

from app.model import Problem, validate

FILENAME = 'Требования и данные.txt'
MARKER = '\n=== ДАННЫЕ ПРИЛОЖЕНИЯ / JSON ===\n'


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()

    def read(self):
        try:
            text = self.path.read_text(encoding='utf-8-sig')
            head, sep, body = text.partition(MARKER)
            if not sep:
                raise ValueError('marker')
            data = json.loads(body)
            validate(data)
            return head, data
        except FileNotFoundError:
            raise Problem(f'В папке программы отсутствует «{FILENAME}». Верните файл из вашей копии.', 500) from None
        except (ValueError, TypeError, KeyError, AttributeError, Problem, RecursionError):
            raise Problem(f'Нарушена структура файла «{FILENAME}». Восстановите его из резервной копии. Исходный файл сохранён.', 500) from None
        except OSError:
            raise Problem('Не удалось прочитать данные. Проверьте подключение флешки и права доступа.', 503) from None

    def save(self, header, data):
        text = header + MARKER + json.dumps(data, ensure_ascii=False, indent=2) + '\n'
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.path.parent, prefix='.kadroteka-',
                                             encoding='utf-8', newline='\n', delete=False) as file:
                temp = Path(file.name)
                file.write(text)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, self.path)
        except OSError:
            raise Problem('Не удалось сохранить изменения. Проверьте свободное место и разрешение на запись на флешку.', 503) from None
        finally:
            if temp is not None:
                try:
                    temp.unlink(missing_ok=True)
                except OSError:
                    pass

    @contextmanager
    def transaction(self, write=False):
        with self.lock:
            header, data = self.read()
            yield data
            if write:
                self.save(header, data)


@contextmanager
def single_instance(folder):
    """Стабильный служебный файл удерживает блокировку ОС и не содержит записей пользователя."""
    try:
        file = (folder / '.kadroteka.lock').open('a+b')
    except OSError:
        raise Problem('Папка недоступна для записи. Полностью распакуйте приложение на флешку и проверьте права доступа.') from None
    with file:
        try:
            if os.name == 'nt':
                import msvcrt
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Problem('Эта копия уже открыта либо носитель не поддерживает блокировку. Проверьте окно с адресом приложения.') from None
        yield
