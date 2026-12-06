"""Explicit-input and untrusted-response boundaries; no provider execution."""
import copy
import inspect
import io
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from test_jev_sensor import sensor, evaluation, questions, ROOT


class SensorBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = evaluation.load_corpus(ROOT / 'corpus/jev-shadow-v2.json')

    def advisory(self, client, **options):
        args = dict(model='explicit-fixture', client=client)
        args.update(options)
        return sensor.run_advisory(self.corpus['cases'][0]['state'], '',
                                   'https://example.invalid', 1, .2, .8, .7, **args)

    @staticmethod
    def response(endpoint, key, payload, timeout):
        answers = {}
        for name, question in payload['questions'].items():
            if question['type'] == 'noul':
                answers[name] = dict(type='noul', noul=.1)
            else:
                choice = next(iter(question['criteria']))
                answers[name] = dict(type='choice', choice=choice, confidence=.9,
                                     probabilities={choice: .9})
        return {'answers': answers}

    def test_explicit_arguments_are_mandatory(self):
        for function, names in ((sensor.run_advisory, ('model', 'client')),
                                (evaluation.evaluate_corpus,
                                 ('model', 'client', 'input_price_per_million_usd'))):
            signature = inspect.signature(function)
            for name in names:
                self.assertIs(signature.parameters[name].default, inspect.Parameter.empty)
                self.assertEqual(signature.parameters[name].kind,
                                 inspect.Parameter.KEYWORD_ONLY)

    def test_invalid_options_rejected_before_client(self):
        client = Mock(side_effect=AssertionError('client must not be called'))
        for model in ('', ' ', None, True):
            with self.subTest(model=model), self.assertRaises(ValueError):
                self.advisory(client, model=model)
        for timeout, negative, positive, confidence in (
                (0, .2, .8, .7), (float('inf'), .2, .8, .7),
                (True, .2, .8, .7), (1, .8, .2, .7),
                (1, .2, .2, .7), (1, -.1, .8, .7),
                (1, .2, 1.1, .7), (1, .2, .8, float('nan')),
                (1, .2, .8, True), (1, .2, .8, '0.7')):
            with self.subTest(values=(timeout, negative, positive, confidence)):
                with self.assertRaises(ValueError):
                    sensor.run_advisory(self.corpus['cases'][0]['state'], '', '',
                                        timeout, negative, positive, confidence,
                                        model='fixture', client=client)
        client.assert_not_called()

    def test_state_shapes_fail_before_client(self):
        client = Mock()
        for state in (None, [], {}, {'kind': [], 'origin': 'fixture', 'text': 'text'},
                      {'kind': 'ci_failure', 'origin': '', 'text': 'text'},
                      dict(self.corpus['cases'][0]['state'], extra=True)):
            with self.subTest(state=state), self.assertRaises(ValueError):
                sensor.run_advisory(state, '', '', 1, .2, .8, .7,
                                    model='fixture', client=client)
        client.assert_not_called()

    def test_response_object_required(self):
        for response in (None, [], 'text', {'answers': []}):
            with self.subTest(response=response), self.assertRaises(sensor.JevError):
                sensor.decode_answers(response, questions.CI_FAILURE_QUESTIONS)

    def test_choice_probabilities_are_bounded(self):
        question = {'answer': {'type': 'choice', 'criteria': {'yes': '', 'no': ''}}}
        for probabilities in (None, [], {'unknown': .5}, {'yes': True},
                              {'yes': float('nan')}, {'yes': float('inf')},
                              {'yes': -.1}, {'yes': 1.1}, {'yes': '0.5'}):
            response = {'answers': {'answer': dict(type='choice', choice='yes',
                        confidence=.8, probabilities=probabilities)}}
            with self.subTest(probabilities=probabilities), self.assertRaises(sensor.JevError):
                sensor.decode_answers(response, question)

    def test_choice_must_be_string(self):
        question = {'answer': {'type': 'choice', 'criteria': {'yes': ''}}}
        with self.assertRaises(sensor.JevError):
            sensor.decode_answers({'answers': {'answer': dict(type='choice', choice=[],
                                  confidence=.8, probabilities={})}}, question)

    def test_usage_unknown_is_not_zero(self):
        for response in ({}, {'usage': None}, {'usage': {}}):
            self.assertEqual(sensor.clean_usage(response),
                             {'input_tokens': None, 'output_tokens': None})
        self.assertEqual(sensor.clean_usage({'usage': {'input_tokens': '012',
                                                       'output_tokens': 0}}),
                         {'input_tokens': 12, 'output_tokens': 0})

    def test_usage_rejects_malformed_values(self):
        for usage in ([], 'value', {'input_tokens': True}, {'input_tokens': -1},
                      {'input_tokens': 1.0}, {'input_tokens': '-1'},
                      {'input_tokens': '١'}, {'input_tokens': '1.0'}):
            with self.subTest(usage=usage), self.assertRaises(sensor.JevError):
                sensor.clean_usage({'usage': usage})

    def test_explicit_client_no_ambient_provider(self):
        client = Mock(side_effect=self.response)
        with patch.dict('os.environ', {'JEV_API_KEY': 'ambient-secret',
                                      'JEV_ENDPOINT': 'https://ambient.invalid'}, clear=True):
            report = self.advisory(client)
        self.assertEqual(client.call_count, 1)
        endpoint, key, payload, timeout = client.call_args.args
        self.assertEqual((endpoint, key, payload['model'], timeout),
                         ('https://example.invalid', '', 'explicit-fixture', 1))
        for field in ('can_authorize', 'changes_execution', 'can_retry_ci', 'can_mark_ci_green'):
            self.assertIs(report[field], False)

    def test_unknown_usage_and_price_propagate(self):
        report = evaluation.evaluate_corpus(self.corpus, '', '', 1, .2, .8, .7,
                  model='fixture', client=self.response, input_price_per_million_usd=None)
        self.assertIsNone(report['usage']['input_tokens'])
        self.assertIsNone(report['usage']['output_tokens'])
        self.assertIsNone(report['usage']['estimated_input_cost_usd'])
        self.assertIsNone(evaluation.price_estimate(None, .042))
        self.assertIsNone(evaluation.sum_known([1, None, 2]))
        self.assertEqual(evaluation.sum_known([1, 2]), 3)

    def test_price_rejected_before_client(self):
        client = Mock()
        for price in (-1, True, float('nan'), float('inf'), '.042'):
            with self.subTest(price=price), self.assertRaises(ValueError):
                evaluation.evaluate_corpus(self.corpus, '', '', 1, .2, .8, .7,
                    model='fixture', client=client, input_price_per_million_usd=price)
        client.assert_not_called()

    def test_failure_does_not_disclose_exception_message(self):
        report = evaluation.failure_report(self.corpus,
                    ValueError('secret-token fixture-only'), model='fixture')
        self.assertEqual(report['error'], 'ValueError')
        self.assertNotIn('secret-token', json.dumps(report))
        self.assertIs(report['can_authorize'], False)

    def test_markdown_is_inert_and_json_unchanged(self):
        report = evaluation.evaluate_corpus(self.corpus, '', '', 1, .2, .8, .7,
                  model='<script>[click](https://example.invalid)\u202e',
                  client=self.response, input_price_per_million_usd=None)
        report['results'][0]['id'] = '|[click](https://example.invalid)\n<script>'
        before = copy.deepcopy(report)
        text = evaluation.markdown(report)
        self.assertNotIn('<script>', text)
        self.assertNotIn('[click]', text)
        self.assertNotIn('\u202e', text)
        self.assertIn('unknown', text)
        self.assertEqual(report, before)

    def test_corpus_shapes_rejected(self):
        for corpus in (None, [], {}, dict(self.corpus, cases=[None] * 50)):
            with self.subTest(corpus=type(corpus)), self.assertRaises(ValueError):
                evaluation.validate_corpus(corpus)
        for field, value in (('id', []), ('state', []), ('expected', []), ('cohort', '')):
            corpus = copy.deepcopy(self.corpus)
            corpus['cases'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                evaluation.validate_corpus(corpus)

    def test_duplicate_and_nonfinite_json_rejected(self):
        for text in ('{"schema_version":2,"schema_version":2}',
                     '{"value":NaN}', '{"value":Infinity}'):
            with self.subTest(text=text), patch.object(Path, 'open', return_value=io.StringIO(text)):
                with self.assertRaises(ValueError):
                    evaluation.load_corpus(Path('synthetic-untrusted.json'))

    def test_corpus_reuses_state_validation_before_client(self):
        client = Mock()
        for field, value in (('origin', ''), ('origin', []), ('text', None),
                             ('text', ''), ('kind', [])):
            corpus = copy.deepcopy(self.corpus)
            corpus['cases'][0]['state'][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                evaluation.evaluate_corpus(corpus, '', '', 1, .2, .8, .7,
                    model='fixture', client=client, input_price_per_million_usd=None)
        client.assert_not_called()
