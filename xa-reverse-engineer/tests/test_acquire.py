from pathlib import Path
import hashlib
import io
import json
import stat
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import acquire
from xa_re import CaseError


class Response(io.BytesIO):
    def __init__(self, data, url='https://example.invalid/sample.zip'):
        super().__init__(data)
        self.headers = {'Content-Length': str(len(data))}
        self.url = url

    def geturl(self):
        return self.url


class Opener:
    def __init__(self, data, url='https://example.invalid/sample.zip', length=None):
        self.data = data
        self.url = url
        self.length = length

    def open(self, request, timeout):
        response = Response(self.data, self.url)
        if self.length is not None:
            response.headers['Content-Length'] = self.length
        return response


class AcquireTests(unittest.TestCase):
    def archive(self, root, entries):
        path = root / 'fixture.zip'
        with zipfile.ZipFile(path, 'w') as target:
            for name, value in entries:
                target.writestr(name, value)
        return path

    def test_download_identity_and_extraction_without_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = self.archive(root, [('repo/.hidden/source.txt', 'authored fixture'), ('repo/a.cs', 'class Example {}')])
            data = fixture.read_bytes()
            receipt = acquire.acquire('https://example.invalid/sample.zip', root / 'reviews', unzip=True, expected_sha256=hashlib.sha256(data).hexdigest(), opener=Opener(data))
            captured = json.loads(Path(receipt['receipt']).read_text())
            self.assertEqual('acquired', captured['status'])
            self.assertEqual(2, len(captured['extracted_files']))
            self.assertEqual('authored fixture', (Path(receipt['source']) / 'extracted/repo/.hidden/source.txt').read_text())
            self.assertEqual(data, fixture.read_bytes())

    def test_hash_mismatch_retains_failed_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CaseError):
                acquire.acquire('https://example.invalid/file', tmp, expected_sha256='0' * 64, opener=Opener(b'authored'))
            receipt = json.loads(next(Path(tmp).rglob('acquisition.json')).read_text())
            self.assertEqual('failed', receipt['status'])
            self.assertTrue(next(Path(tmp).rglob('artifact.partial')).is_file())

    def test_size_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CaseError):
                acquire.acquire('https://example.invalid/file', tmp, max_bytes=2, opener=Opener(b'authored'))
            self.assertEqual('failed', json.loads(next(Path(tmp).rglob('acquisition.json')).read_text())['status'])

    def test_incomplete_extra_or_invalid_content_length_never_succeeds(self):
        for length in ['100', '1', '-1', 'NaN']:
            with self.subTest(length=length), tempfile.TemporaryDirectory() as tmp:
                with self.assertRaises(CaseError):
                    acquire.acquire('https://example.invalid/file', tmp, opener=Opener(b'partial', length=length))
                receipt = json.loads(next(Path(tmp).rglob('acquisition.json')).read_text())
                self.assertEqual('failed', receipt['status'])
                self.assertNotIn('artifact', receipt)

    def test_bad_schemes_and_credentials_do_not_create_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            for url in ['http://example.invalid/a', 'file:///c:/a', 'https://' + 'example:EXAMPLE_NOT_REAL@example.invalid/a']:
                with self.subTest(url=url), self.assertRaises(CaseError):
                    acquire.acquire(url, Path(tmp) / 'unused')
            self.assertFalse((Path(tmp) / 'unused').exists())

    def test_redirect_downgrade_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CaseError):
                acquire.acquire('https://example.invalid/file', tmp, opener=Opener(b'a', 'http://example.invalid/file'))

    def test_archive_traversal_and_windows_ambiguous_names(self):
        for name in ['../outside', '/absolute', 'C:/absolute', 'a/../../outside', 'a/stream:alternate', 'NUL.txt', 'name.']:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                path = self.archive(root, [(name, 'authored')])
                with self.assertRaises(CaseError):
                    acquire.extract_zip(path, root / 'out')
                self.assertFalse((root / 'out').exists())

    def test_archive_links_collisions_and_budgets(self):
        cases = [[('A', 'one'), ('a', 'two')], [('file', 'one'), ('file/child', 'two')]]
        for entries in cases:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                with self.assertRaises(CaseError):
                    acquire.extract_zip(self.archive(root, entries), root / 'out')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'link.zip'
            link = zipfile.ZipInfo('link')
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            with zipfile.ZipFile(path, 'w') as target:
                target.writestr(link, '../outside')
            with self.assertRaises(CaseError):
                acquire.extract_zip(path, root / 'out')
            path = self.archive(root, [('a', 'abc'), ('b', 'def')])
            with self.assertRaises(CaseError):
                acquire.extract_zip(path, root / 'out', max_files=1)
            with self.assertRaises(CaseError):
                acquire.extract_zip(path, root / 'out', max_expanded_bytes=5)

    def test_existing_extraction_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / 'out'
            out.mkdir()
            (out / 'a').write_text('keep')
            with self.assertRaises(CaseError):
                acquire.extract_zip(self.archive(root, [('a', 'replace')]), out)
            self.assertEqual('keep', (out / 'a').read_text())


if __name__ == '__main__':
    unittest.main()
