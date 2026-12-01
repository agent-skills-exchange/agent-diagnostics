"""Conservative OH1 local-path provenance; no fixture commands are executed."""
import pytest
from skillspector.nodes.analyzers.static_patterns_output_handling import analyze


def oh1(source):
    return [finding for finding in analyze(source, 'fixture.py', 'python') if finding.rule_id == 'OH1']


TEMP = '''import subprocess, tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as work:
    output = Path(work) / "report.json"
    subprocess.run(["scanner", "--output", str(output)], shell=False)
'''


@pytest.mark.parametrize('source', [
    'import subprocess\noutput = "/private/report.json"\nsubprocess.run(["scanner", "--output", output], shell=False)',
    TEMP,
    TEMP.replace('Path', 'LocalPath').replace('from pathlib import LocalPath', 'from pathlib import Path as LocalPath'),
    TEMP.replace('tempfile', 'tf').replace('import subprocess, tf', 'import subprocess\nimport tempfile as tf'),
    TEMP.replace('subprocess.run([', 'subprocess.run(args=['),
])
def test_known_local_path(source):
    assert not oh1(source)


@pytest.mark.parametrize('source', [
    'import subprocess\noutput = model_response()\nsubprocess.run(["tool", output], shell=False)',
    'import subprocess\ndef run(output):\n    subprocess.run(["tool", output], shell=False)',
    'import subprocess\noutput = "/private/script.py"\nsubprocess.run([output], shell=False)',
    'import subprocess\noutput = "/private/script.py"\nsubprocess.run(["tool"], executable=output)',
    'import subprocess\noutput = "/private/report.json"\nsubprocess.run(["tool"], input=output)',
    'import subprocess\noutput = "/private/report.json"\nsubprocess.run(["tool", open(output).read()])',
    'import subprocess\noutput = "/private/report.json"\noutput = model_response()\nsubprocess.run(["tool", output])',
    'import subprocess\noutput = "/private/report.json"\nif condition:\n    output = model_response()\nsubprocess.run(["tool", output])',
    'import subprocess\noutput = "/private/report.json"\ndef mutate():\n    global output\n    output = model_response()\nsubprocess.run(["tool", output])',
    'import subprocess\noutput = "/private/report.json"\nexec(code)\nsubprocess.run(["tool", output])',
    TEMP.replace('Path(work)', 'Path(model_response())'),
    TEMP.replace('"report.json"', 'model_response()'),
    TEMP.replace('str(output)', 'open(output).read()'),
    TEMP.replace('subprocess.run', 'subprocess.getoutput').replace('["scanner", "--output", str(output)], shell=False', 'output'),
    TEMP.replace('from pathlib import Path', 'from custom import Path'),
    TEMP.replace('with tempfile.TemporaryDirectory()', 'tempfile.TemporaryDirectory = provider\nwith tempfile.TemporaryDirectory()'),
    TEMP.replace('with tempfile.TemporaryDirectory()', 'alias = tempfile\nalias.TemporaryDirectory = provider\nwith tempfile.TemporaryDirectory()'),
    TEMP.replace('with tempfile.TemporaryDirectory()', 'str = model_response\nwith tempfile.TemporaryDirectory()'),
    TEMP.replace('with tempfile.TemporaryDirectory()', 'def other(Path):\n    pass\nwith tempfile.TemporaryDirectory()'),
    TEMP.replace('with tempfile.TemporaryDirectory()', 'with other_provider()'),
    TEMP.replace('subprocess.run(["scanner", "--output", str(output)], shell=False)', 'subprocess.run([str(output)], shell=False)'),
    TEMP.replace('"report.json"', '"../report.json"'),
])
def test_unknown_or_executable_provenance_stays_flagged(source):
    assert oh1(source)
