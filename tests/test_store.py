from pathlib import Path
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from app.model import Problem
from app.storage import FILENAME, Store, single_instance

ORIGINAL = Path(__file__).resolve().parents[1] / FILENAME


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / FILENAME
        shutil.copyfile(ORIGINAL, self.file)
        self.store = Store(self.file)

    def test_restart_preserves_document_header_and_data(self):
        header, _ = self.store.read()
        with self.store.transaction(write=True) as data:
            data['catalog'][0]['minutes'] += 1
            expected = data['catalog'][0]['minutes']
        reread, saved = Store(self.file).read()
        self.assertEqual(reread, header)
        self.assertEqual(saved['catalog'][0]['minutes'], expected)

    def test_io_failure_preserves_original_bytes(self):
        original = self.file.read_bytes()
        with patch('app.storage.os.replace', side_effect=PermissionError), self.assertRaisesRegex(Problem, 'сохранить'):
            with self.store.transaction(write=True) as data:
                data['catalog'].clear()
        self.assertEqual(self.file.read_bytes(), original)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])

    def test_corruption_including_semantic_damage(self):
        for text in ['сломан документ', self.file.read_text(encoding='utf-8').replace('"version": 1', '"version": 2')]:
            self.file.write_text(text, encoding='utf-8')
            with self.assertRaisesRegex(Problem, 'структура'):
                with self.store.transaction(write=True):
                    self.fail('Повреждённый файл открыт на запись')
            self.assertEqual(self.file.read_text(encoding='utf-8'), text)

    def test_failed_transaction_rolls_back(self):
        original = self.file.read_bytes()
        with self.assertRaises(Problem):
            with self.store.transaction(write=True) as data:
                data['catalog'].clear()
                raise Problem('Отмена')
        self.assertEqual(self.file.read_bytes(), original)

    def test_parallel_writes_are_serialized(self):
        initial = self.store.read()[1]['catalog'][0]['minutes']
        def increment(_):
            with self.store.transaction(write=True) as data:
                data['catalog'][0]['minutes'] += 1
        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(increment, range(8)))
        self.assertEqual(self.store.read()[1]['catalog'][0]['minutes'], initial + 8)

    def test_single_instance_lock(self):
        with single_instance(self.file.parent):
            with self.assertRaises(Problem):
                with single_instance(self.file.parent):
                    self.fail('Два процесса получили блокировку')
        with single_instance(self.file.parent):
            self.assertTrue(self.file.exists())
