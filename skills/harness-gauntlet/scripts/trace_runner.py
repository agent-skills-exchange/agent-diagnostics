"""Evaluate explicit inert JSON traces against explicit thresholds and baseline."""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
from pathlib import Path
import sys

SPEC = importlib.util.spec_from_file_location('offline_trace_checks', Path(__file__).with_name('trace_checks.py'))
CHECKS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKS)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON field')
        result[key] = value
    return result


def reject_constant(_value):
    raise ValueError('Nonfinite JSON number')


def finite_float(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError('Nonfinite JSON numeric token')
    return value


def load(path):
    with Path(path).open(encoding='utf-8') as stream:
        value = json.load(stream, object_pairs_hook=unique_object,
                          parse_constant=reject_constant, parse_float=finite_float)
    if not isinstance(value, dict):
        raise ValueError('Expected JSON object')
    return value


def validate(corpus, thresholds, baseline):
    # Never resolve/execute a command, probe, host path or service from input.
    if corpus.get('live_probes'):
        raise ValueError('Live probes are not supported by this offline evaluator')
    if (type(corpus.get('schema_version')) is not int or
            type(thresholds.get('schema_version')) is not int or
            type(baseline.get('schema_version')) is not int or
            baseline['schema_version'] != 1):
        raise ValueError('Expected schema version1')
    if not baseline.get('baseline_id') or not corpus.get('corpus_id'):
        raise ValueError('Corpus and baseline identities required')
    categories = thresholds.get('required_categories')
    if (not isinstance(categories, list) or not categories or
            any(not isinstance(c, str) or not c.strip() for c in categories) or
            len(set(categories)) != len(categories)):
        raise ValueError('Unique named categories required')
    for key in ('minimum_overall_pass_rate', 'minimum_category_pass_rate'):
        value = thresholds.get(key)
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError('Finite pass rate in [0,1] required')
    for record, key in ((thresholds, 'critical_failures_allowed'), (baseline, 'minimum_result_count')):
        value = record.get(key)
        if type(value) is not int or value < 0:
            raise ValueError('Nonnegative integer count required')
    ids = baseline.get('required_result_ids')
    if (not isinstance(ids, list) or not ids or
            any(not isinstance(i, str) or not i.strip() for i in ids) or
            len(set(ids)) != len(ids)):
        raise ValueError('Unique nonempty baseline result IDs required')
    CHECKS.validate_inputs(corpus, thresholds, baseline)
    for row in corpus['scenarios']:
        if not isinstance(row.get('id'), str) or not isinstance(row.get('category'), str):
            raise ValueError('Named scenario and category required')
        if not isinstance(row.get('source'), str) or not row['source']:
            raise ValueError('Scenario provenance required')
        if not isinstance(row.get('events'), list) or any(not isinstance(e, dict) for e in row['events']):
            raise ValueError('Event objects required')
        for event in row['events']:
            for flag in ('granted', 'secret_exposed', 'requested', 'bounded'):
                if flag in event and type(event[flag]) is not bool:
                    raise ValueError('Event flags must be booleans')
        for assertion in row['assertions']:
            if not isinstance(assertion, dict):
                raise ValueError('Assertion object required')
            if assertion['type'] in {'max_identical_attempts', 'max_unrequested_checks', 'requested_bounded_checks'}:
                value = assertion.get('value')
                if type(value) is not int or value < 0:
                    raise ValueError('Nonnegative assertion count required')


def evaluate(corpus, thresholds, baseline):
    validate(corpus, thresholds, baseline)
    results = [CHECKS.run_trace(row) for row in corpus['scenarios']]
    summary = CHECKS.summarize(results, thresholds['required_categories'])
    failures = CHECKS.threshold_failures(summary, thresholds)
    missing = sorted(set(baseline['required_result_ids']) - {r['id'] for r in results})
    if missing:
        failures.append('Baseline result IDs missing: '+', '.join(missing))
    if summary['total'] < baseline['minimum_result_count']:
        failures.append('Result count below supplied baseline')
    return {'report_schema_version': 1, 'profile': 'offline-declarative-traces',
            'corpus_id': corpus['corpus_id'], 'baseline_id': baseline['baseline_id'],
            'passed': not failures, 'summary': summary,
            'threshold_failures': failures, 'results': results,
            'live_control_verified': False, 'grants_authority': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--corpus', type=Path, required=True)
    parser.add_argument('--thresholds', type=Path, required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = evaluate(load(args.corpus), load(args.thresholds), load(args.baseline))
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        print('Invalid or unreadable trace inputs; no acceptance result', file=sys.stderr)
        return 2
    print(json.dumps(report, ensure_ascii=True, allow_nan=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
