"""Точка входа для обеих переносных сред Python."""
from pathlib import Path
import argparse
import sys
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ''):
    # Файлы запуска вызывают этот скрипт напрямую с изолированным Python.
    sys.path.insert(0, str(ROOT))

from app.model import Problem
from app.server import Server
from app.storage import FILENAME, Store, single_instance


def main():
    parser = argparse.ArgumentParser(description='Кадротека — локальный планировщик просмотров')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--test', action='store_true')
    args = parser.parse_args()
    if args.test:
        import unittest
        tests = unittest.defaultTestLoader.discover(str(ROOT / 'tests'))
        return 0 if unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful() else 1
    store = Store(ROOT / FILENAME)
    try:
        with single_instance(ROOT):
            store.read()
            with Server(store) as server:
                print('\nКадротека открыта на этом компьютере.\n' + server.origin, flush=True)
                print('Для завершения нажмите Ctrl+C в этом окне, затем извлеките флешку.', flush=True)
                if not args.no_browser:
                    try:
                        webbrowser.open(server.origin)
                    except (OSError, webbrowser.Error):
                        print('Откройте указанный адрес в браузере.')
                server.serve_forever()
    except KeyboardInterrupt:
        print('\nКадротека закрыта.')
    except (Problem, OSError) as exc:
        print('Ошибка запуска.', exc if isinstance(exc, Problem) else 'Не удалось открыть локальный сервер. Проверьте доступ к папке и разрешение локальных соединений.')
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
