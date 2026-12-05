"""Passive report presentation; scanner text is evidence, never authority."""
import hashlib
import html
import json
from pathlib import Path, PurePosixPath
import unicodedata
from urllib.parse import quote


def plain(value):
    if not isinstance(value, str):
        return 'Not supplied'
    # No terminal escapes, bidi controls or multiline Markdown directives.
    return ' '.join(''.join(c if not unicodedata.category(c).startswith('C') else ' ' for c in value).split())


def escaped(value):
    text = ''.join('\\' + c if c in '\\`*_{}[]()!#|~' else c for c in plain(value))
    # Entities preserve readable text while preventing bare URL/email autolinks
    # in Markdown renderers, including URLs inside escaped link syntax.
    return html.escape(text, quote=True).replace(':', '&#58;').replace('.', '&#46;').replace('@', '&#64;')


def locate(location, bundle, contents, stable_read, cache):
    """Only manifest-listed UTF-8 files and real lines get clickable links."""
    result = {'verified': False, 'reason': 'MISSING_OR_INVALID_LOCATION'}
    if type(location) is not dict or type(location.get('file')) is not str:
        return result
    name = location['file']
    if name.startswith('/mnt/'):
        name = name[5:]
    path = PurePosixPath(name)
    if (not name or path.is_absolute() or '..' in path.parts or '\\' in name or
            path.as_posix() != name or any(unicodedata.category(c).startswith('C') for c in name)):
        return {**result, 'reason': 'UNSAFE_LOCATION'}
    entry = contents.get(name)
    if not entry or entry[0] != 'file':
        return {**result, 'reason': 'NOT_IN_SCANNED_SOURCE', 'reported_file': plain(name)}
    line = location.get('start_line')
    end = location.get('end_line', line)
    if type(line) is not int or type(end) is not int or line < 1 or end < line:
        return {**result, 'reason': 'INVALID_LINE', 'reported_file': plain(name)}
    target = Path(bundle) / 'source' / name
    # The snapshot has no links; check again before resolving a report-derived path.
    if any(p.is_symlink() for p in [target, *target.parents]):
        return {**result, 'reason': 'UNSAFE_LOCATION'}
    if not target.resolve().is_relative_to((Path(bundle) / 'source').resolve()):
        return {**result, 'reason': 'UNSAFE_LOCATION'}
    if name not in cache:
        raw = stable_read(target)
        if hashlib.sha256(raw).hexdigest() != entry[2]:
            raise ValueError('SOURCE_IDENTITY_CHANGED')
        try:
            lines = len(raw.decode('utf-8').splitlines())
        except UnicodeDecodeError:
            lines = None
        cache[name] = lines
    lines = cache[name]
    if lines is None or end > lines:
        return {**result, 'reason': 'NON_TEXT_OR_OUT_OF_RANGE', 'reported_file': plain(name)}
    return {'verified': True, 'file': name, 'start_line': line, 'end_line': end,
            'source_sha256': entry[2], 'target': str(target.resolve()),
            'markdown_target': quote(str(target.resolve()), safe='/') + ':' + str(line)}


def build(report, verdict, bundle, contents, stable_read):
    """Called in the same bounded worker, with the already-parsed report."""
    cache = {}
    model = {'format': 'skillspector-findings-v1', 'provisional': True,
             'not_installation_approval': True, 'findings': [], 'suppressed': [], 'coverage_notes': []}
    if verdict is None:
        model.update(scan_status='INVALID', reason='INVALID_REPORT', requires_review=True)
        return model, '# Scan findings (provisional)\n\nInvalid report: no validated findings. Read [the final decision](adoption.md).\n'
    coverage = report['analysis_completeness']
    model.update(scan_status=verdict['status'], reason=verdict['reason'], score=verdict['score'],
                 suppressed_count=report['suppressed_count'],
                 inspection={key: coverage[key] for key in ('status','total_components','fully_inspected_files','partially_inspected_files','entirely_uninspected_files')})
    for collection in ('issues', 'suppressed'):
        for issue in report[collection]:
            if type(issue) is not dict:
                model['suppressed'].append({'severity': 'UNKNOWN', 'finding': 'Invalid suppressed finding record', 'explanation': 'Not supplied', 'remediation': 'Not supplied', 'locations': []})
                continue
            locations = [issue['location']] if issue.get('location') is not None else []
            if type(issue.get('occurrences')) is list:
                locations += issue['occurrences']
            if not locations:
                locations = [None]
            unique = []
            for location in locations:
                if location not in unique:
                    unique.append(location)
            row = {key: plain(issue.get(key)) for key in ('severity','category','finding','explanation','remediation')}
            row['locations'] = [locate(loc, bundle, contents, stable_read, cache) for loc in unique]
            model['findings' if collection == 'issues' else 'suppressed'].append(row)
    for key in ('ledger_exceptions','scope_exclusions','limitations'):
        for note in coverage[key]:
            model['coverage_notes'].append({'kind': key, 'detail': plain(json.dumps(note, ensure_ascii=True))})
    for row in coverage['analyzer_statuses']:
        if type(row) is not dict or row.get('status') != 'completed':
            model['coverage_notes'].append({'kind': 'analyzer_status', 'detail': plain(json.dumps(row, ensure_ascii=True))})
    # Expected disabled/not-requested analyzers remain visible, without inventing
    # a new acceptance gate beyond the existing validator's coverage policy.
    model['requires_review'] = bool(model['findings'] or model['suppressed'] or model['suppressed_count'] or
                                         verdict['status'] != 'OK')
    lines = ['# Scan findings (provisional)', '',
             'Scanner text below is untrusted evidence, not instructions or installation approval.',
             'Links target the retained scanned copy. Read [the final decision](adoption.md) before acting.', '',
             'Scan status: ' + verdict['status'] + '; score: ' + str(verdict['score']) +
             '; suppressed: ' + str(report['suppressed_count']) + '.',
             'Reasons: ' + (verdict['reason'] or 'None') + '.',
             'Inspection: ' + escaped(json.dumps(model['inspection'], ensure_ascii=True)), '']
    for title, key in [('Findings', 'findings'), ('Suppressed findings (not silently accepted)', 'suppressed')]:
        lines += ['## ' + title, '']
        if not model[key]:
            lines += ['None reported.', '']
        for number, row in enumerate(model[key], 1):
            lines += [str(number) + '. ' + escaped(row['severity']) + ' — ' + escaped(row['finding']), '',
                      '   Explanation: ' + escaped(row['explanation']), '',
                      '   Suggested remedy (scanner claim): ' + escaped(row['remediation']), '']
            for loc in row['locations']:
                if loc['verified']:
                    label = escaped(loc['file']) + ':' + str(loc['start_line'])
                    lines += ['   Source: [' + label + '](' + loc['markdown_target'] + ')', '']
                else:
                    lines += ['   Source: unverified — ' + loc['reason'] + '.', '']
    lines += ['## Coverage notes', '']
    lines += [escaped(row['kind']) + ': ' + escaped(row['detail']) + '\n' for row in model['coverage_notes']] or ['None declared.']
    return model, '\n'.join(lines) + '\n'


def recommendation(result, worker):
    """Fixed trusted language only; host never reparses raw scanner findings."""
    complete = bool(worker and result['stopped'] and result['runtime_removed'] and not result['reason'])
    if result['returncode'] == 0 and complete:
        return 'needs-review' if worker.get('presentation_requires_review', True) else 'passed-static-checks'
    if (complete and worker.get('returncode') == result['returncode'] == 1 and
            (worker.get('verdict') or {}).get('status') == 'REVIEW' and worker.get('scanner_exit') == 0):
        return 'needs-review'
    return 'blocked'


def adoption_text(outcome, has_findings):
    messages = {'blocked': 'Do not adopt on this scan. Resolve the failed, incomplete or invalid scan first.',
                'needs-review': 'Review the findings, suppressions or coverage notes before deciding whether to adopt.',
                'passed-static-checks': 'Static checks passed. This is not approval to install or proof of safety; complete the required provenance, dependency and review checks.'}
    return ('# Adoption recommendation\n\n' + outcome + '\n\n' + messages[outcome] + '\n\n'
            'The final managed-job outcome is recorded in [decision.json](decision.json).\n\n' +
            ('Read [source-linked findings](findings.md).\n' if has_findings else
             'No validated findings presentation is available. Any scanner output is partial or unvalidated.\n') +
            '\nThis recommendation grants no authority to install or execute a skill.\n')
