import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import skillspector_runtime as runtime


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root/'candidate'; self.source.mkdir()
        self.env = self.root/'venv'; (self.env/'bin').mkdir(parents=True)
        (self.env/'pyvenv.cfg').write_text('synthetic only\n')
        self.python = self.root/'python'; (self.python/'bin').mkdir(parents=True)
        self.interpreter = self.python/'bin/python3'; self.interpreter.write_text('fixture')
        self.scanner = self.env/'bin/scanner'
        self.scanner.write_text('#!' + str(self.interpreter) + '\n')
        for p in [self.env, self.python, self.scanner, self.interpreter]: p.chmod(0o700)

    def check(self, roots):
        with mock.patch.dict(os.environ, {'SKILLSPECTOR_RUNTIME_ROOTS': json.dumps(roots)}):
            return runtime.bindings(self.scanner, self.source)

    def test_explicit_dedicated_environment_and_actual_interpreter(self):
        self.assertEqual(self.check([str(self.env), str(self.python)]), [self.env, self.python])

    def test_without_extra_mounts_only_scanner_file(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(runtime.bindings(self.scanner, self.source), [self.scanner])

    def test_unknown_broad_relative_and_missing_roots_refused(self):
        for p in [self.root, self.source, Path.home(), Path('/'), Path('/usr'), Path('relative'), self.root/'missing']:
            with self.subTest(path=str(p)), self.assertRaises((ValueError, OSError)):
                self.check([str(self.env), str(p)])

    def test_scanner_cannot_be_omitted(self):
        with self.assertRaises(ValueError): self.check([str(self.python)])

    def test_malformed_empty_and_wrong_types_refused(self):
        for text in ['{', '{}', '[]', '[false]', '"text"']:
            with self.subTest(text=text), mock.patch.dict(os.environ, {'SKILLSPECTOR_RUNTIME_ROOTS': text}):
                with self.assertRaises(ValueError): runtime.bindings(self.scanner, self.source)

    def test_group_writable_and_symlink_roots_refused(self):
        self.env.chmod(0o770)
        with self.assertRaises(ValueError): self.check([str(self.env)])
        self.env.chmod(0o700)
        alias = self.root/'alias'; alias.symlink_to(self.env)
        with self.assertRaises(ValueError): self.check([str(alias)])

    def test_source_overlap_refused(self):
        with mock.patch.dict(os.environ, {'SKILLSPECTOR_RUNTIME_ROOTS': json.dumps([str(self.env)])}):
            with self.assertRaises(ValueError): runtime.bindings(self.scanner, self.env)

    def test_ambiguous_interpreter_refused(self):
        self.scanner.write_text('#!/usr/bin/env python3\n')
        with self.assertRaises(ValueError): self.check([str(self.env)])
