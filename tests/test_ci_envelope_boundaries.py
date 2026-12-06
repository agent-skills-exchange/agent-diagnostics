"""Reducer migration corrections; no provider, model or live CI execution."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_ci_failure_envelope import ENVELOPE


class EnvelopeBoundaries(unittest.TestCase):
    def test_artifact_digest_is_never_shortened_or_coerced(self):
        for value in ('a'*65, 'a'*64+'\n', ' '+ 'a'*64, 'z'*64, 123, [], {}, True):
            with self.subTest(value=value), self.assertRaises(ENVELOPE.EnvelopeError):
                ENVELOPE.extract_envelope('error: failure', {'artifact_sha256':value})
        result = ENVELOPE.extract_envelope('error: failure', {'artifact_sha256':'A'*64})
        self.assertEqual(result['artifact_identity']['sha256'], 'a'*64)

    def test_cli_reads_only_bound_plus_loss_marker(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log, context = root/'log.txt', root/'context.json'
            log.write_text('noise\n'*100 + 'error: outside acquired window')
            context.write_text('{}')
            output = StringIO()
            with patch.object(ENVELOPE, 'MAX_LOG_CHARS', 16), \
                 patch('sys.argv', ['envelope','extract','--log',str(log),'--context',str(context)]), \
                 redirect_stdout(output):
                self.assertEqual(ENVELOPE.main(), 0)
            result = json.loads(output.getvalue())
            self.assertTrue(result['input_truncated'])
            self.assertIsNone(result['first_specific_error'])
            self.assertNotIn('outside acquired window', output.getvalue())

    def test_absent_digest_keeps_existing_log_inference_without_verification_claim(self):
        result = ENVELOPE.extract_envelope('error: failure sha256='+ 'b'*64, {})
        self.assertEqual(result['artifact_identity']['sha256'], 'b'*64)

    def test_corpus_builder_retains_supported_cohorts_and_rejects_unknown(self):
        fixtures = {'schema_version':1,'corpus_id':'synthetic','fixture_id':'synthetic',
                    'cases':[{'id':'one','log':'main.c:4:2: error: undeclared',
                              'context':{},'expected':{},'cohort':'kiosk'}]}
        corpus = ENVELOPE.build_holdout_corpus(fixtures)
        self.assertEqual(corpus['cases'][0]['cohort'], 'kiosk')
        fixtures['cases'][0]['cohort'] = 'android_frdm'
        self.assertEqual(ENVELOPE.build_holdout_corpus(fixtures)['cases'][0]['cohort'], 'android_frdm')
        fixtures['cases'][0]['cohort'] = 'unsupported'
        with self.assertRaises(ENVELOPE.EnvelopeError):
            ENVELOPE.build_holdout_corpus(fixtures)

    def test_pattern_redaction_is_not_all_sensitive_data_detection(self):
        text, count = ENVELOPE.sanitize_text('private-project-name opaque-unlabelled-value')
        self.assertEqual(count, 0)
        self.assertIn('opaque-unlabelled-value', text)
