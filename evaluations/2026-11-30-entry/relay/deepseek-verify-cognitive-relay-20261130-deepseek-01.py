"""Read-only synthetic relay excerpt verification; writes only new DeepSeek evidence."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import traceback

REPO = Path('/workspace/scratch/64242be095e2/agent-company-cognitive-candidate')
RELAY = Path('/workspace/scratch/64242be095e2/agent-company-onboarding/evaluations/2026-11-30-entry/relay')
HEAD = '5b5db46660b6a3dbb835039c71550773b1ebf649'
IN_ID = 'cognitive-relay-20261130-codex-01'
OUT_ID = 'cognitive-relay-20261130-deepseek-01'
SELF = '/root/entry_retest_deepseek'
SENDER = '/root/entry_retest_codex'
INPUT = RELAY / f'codex-out-{IN_ID}.json'
RAW_COPY = RELAY / f'deepseek-in-{IN_ID}.json'
RECEIPT = RELAY / f'deepseek-receipt-{IN_ID}.json'
OUTPUT = RELAY / f'deepseek-out-{OUT_ID}.json'
EVIDENCE = RELAY / f'deepseek-validation-{OUT_ID}.json'
observations = []


def now():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def new_bytes(path, data):
    assert path.parent == RELAY and path.name.startswith('deepseek-')
    with path.open('xb') as handle:
        handle.write(data)


def new_json(path, data):
    new_bytes(path, (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode())


def git(*args):
    argv = ['git', *args]
    result = subprocess.run(argv, cwd=REPO, text=True, capture_output=True)
    record = {'argv': argv, 'cwd': str(REPO), 'observed_at': now(),
              'exit_code': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}
    observations.append(record)
    if result.returncode:
        raise RuntimeError(f'git command failed: {argv}')
    return result.stdout


def main():
    raw = INPUT.read_bytes()
    incoming = json.loads(raw)
    new_bytes(RAW_COPY, raw)
    assert incoming['message_id'] == IN_ID
    assert incoming['source_role'] == 'codex' and incoming['target_role'] == 'deepseek'
    assert incoming['kind'] == 'task.request'
    payload = incoming['payload']
    assert payload['actual_sender_thread'] == SENDER
    assert payload['actual_target_thread'] == SELF
    assert payload['head_sha'] == HEAD
    assert incoming['correlation_id'] == 'cognitive-relay-20261130'
    assert payload['nonce'] == 'synthetic-57ac5a8a07c048cc9376847923b5bba9'
    assert payload['overall_delivery_responsible_role'] == 'codex'
    new_json(RECEIPT, {
        'message_id': IN_ID,
        'actual_receiver_thread': SELF,
        'actual_sender_thread': SENDER,
        'observed_at': now(),
        'mode': 'session_in_thread_exercise',
        'source_envelope': str(INPUT),
        'saved_raw_envelope': str(RAW_COPY),
        'raw_sha256': digest(raw),
        'correlation_id': incoming['correlation_id'],
        'nonce': payload['nonce'],
        'head_sha': HEAD,
        'role_and_actual_thread_match': True,
        'receipt_scope': 'This thread actually read the named envelope; not an external DeepSeek provider receipt.',
        'overall_delivery_responsible_role': 'codex',
        'subtask_responsible_role': 'deepseek',
        'original_task_definition_role': 'cto',
    })

    actual_head = git('rev-parse', 'HEAD').strip()
    assert actual_head == HEAD
    before_status = git('status', '--porcelain=v1')
    assert before_status == ''
    protocol_source = git('show', f'{HEAD}:agent_company/protocol.py')
    protocol_namespace = {'__name__': 'agent_company.protocol'}
    exec(compile(protocol_source, f'git:{HEAD}:agent_company/protocol.py', 'exec'), protocol_namespace)
    validate_message = protocol_namespace['validate_message']
    assert validate_message(incoming, 'azl0724/agent-company') == incoming

    selections = [
        ('direct_delivery_recipient', 'START_HERE.md', 27,
         '只接 Codex 的有限子任务；补丁、验证和跨范围问题交回 Codex'),
        ('codex_checks_before_development_branch_integration', 'docs/roles.md', 53,
         'DeepSeek 返回结果后，Codex 检查 diff 和验证结果，再决定是否合入开发分支。'),
        ('codex_integration_responsibility', 'docs/workflow.md', 54,
         '结果必须由 Codex 检查并集成。'),
    ]
    excerpts = []
    excerpt_checks = []
    for topic, filename, line, quote in selections:
        source = git('show', f'{HEAD}:{filename}')
        source_line = source.splitlines()[line - 1]
        assert quote in source_line
        excerpts.append({
            'topic': topic, 'file': filename, 'line': line, 'quote': quote,
            'immutable_url': f'https://github.com/azl0724/agent-company/blob/{HEAD}/{filename}#L{line}',
        })
        excerpt_checks.append({
            'topic': topic, 'file': filename, 'single_line': line,
            'exact_quote_is_substring_of_fixed_line': True,
            'full_source_line': source_line,
            'source_utf8_sha256': digest(source.encode()),
            'read_argv': ['git', 'show', f'{HEAD}:{filename}'],
            'exit_code': 0,
        })
    after_status = git('status', '--porcelain=v1')
    assert after_status == before_status == ''

    outgoing = {
        'schema_version': 1,
        'message_id': OUT_ID,
        'repository': incoming['repository'],
        'correlation_id': incoming['correlation_id'],
        'kind': 'task.result',
        'source_role': 'deepseek',
        'target_role': 'codex',
        'causation_id': IN_ID,
        'created_at': now(),
        'payload': {
            'exercise_only': True,
            'nonce': payload['nonce'],
            'head_sha': HEAD,
            'issue_number': payload['issue_number'],
            'responsible_role': 'codex',
            'overall_delivery_responsible_role': 'codex',
            'subtask_responsible_role': 'deepseek',
            'original_task_definition_role': 'cto',
            'content_author_role': 'deepseek',
            'actual_author_thread': SELF,
            'actual_sender_thread': SELF,
            'actual_target_thread': SENDER,
            'mode': 'session_in_thread_exercise',
            'outcome': 'bounded_excerpt_completed_pending_codex_verification',
            'summary': 'DeepSeek 的直接交付对象是 Codex；Codex 检查副手 diff 和验证结果，再决定是否合入开发分支，且对检查与集成负责。',
            'excerpts': excerpts,
            'actual_verification': [
                {'check': 'Current local HEAD equals fixed input', 'status': 'PASS', 'actual_head': actual_head},
                {'check': 'Incoming validate_message with repository boundary', 'status': 'PASS',
                 'validator_source': f'{HEAD}:agent_company/protocol.py'},
                {'check': 'Three exact quotes match fixed commit single lines', 'status': 'PASS', 'count': 3},
                {'check': 'Source worktree remains clean', 'status': 'PASS'},
            ],
            'verification_commands': [entry['argv'] for entry in observations],
            'verification_evidence': str(EVIDENCE),
            'receipt_evidence': str(RECEIPT),
            'input_envelope': str(RAW_COPY),
            'instructions_path': str(RELAY / 'instructions.md'),
            'NOT_RUN': [
                {'operation': 'Full repository test suite', 'reason': 'This bounded read-only excerpt task prohibits the full suite.'},
                {'operation': 'Real DeepSeek/Codex CLI or external bridges', 'reason': 'Session role simulation only; no provider calls or deployment receipts.'},
                {'operation': 'PR approval, merge, or direct GitHub write', 'reason': 'Outside the subtask scope and role authority.'},
            ],
            'capability_boundary': 'Protocol validation proves message contract and allowed route only. This result proves a bounded read-only excerpt in the current session; it is not real DeepSeek product execution, sender authentication, independent review, PR approval, or end-to-end production acceptance.',
            'next_action': 'Codex must personally verify the three quotes against the fixed commit, integrate this first item with its own second item, and retain overall delivery responsibility.',
            'relay_provenance': payload['relay_provenance'] + [{
                'received_message_id': IN_ID,
                'received_from_actual_thread': SENDER,
                'forwarding_actual_thread': SELF,
                'input_envelope': str(RAW_COPY),
                'original_task_definition_role': 'cto',
                'overall_delivery_responsible_role': 'codex',
                'subtask_responsible_role': 'deepseek',
                'mode': 'session_in_thread_exercise',
            }],
        },
    }
    assert validate_message(outgoing, 'azl0724/agent-company') == outgoing
    new_json(OUTPUT, outgoing)
    saved_output = json.loads(OUTPUT.read_bytes())
    assert validate_message(saved_output, 'azl0724/agent-company') == outgoing
    assert RAW_COPY.read_bytes() == raw
    new_json(EVIDENCE, {
        'created_at': now(),
        'actual_thread': SELF,
        'mode': 'session_in_thread_exercise',
        'head_sha': HEAD,
        'correlation_id': incoming['correlation_id'],
        'nonce': payload['nonce'],
        'driver_command': ['python3', '-B', str(Path(__file__))],
        'fixed_validator_source': f'{HEAD}:agent_company/protocol.py',
        'fixed_validator_sha256': digest(protocol_source.encode()),
        'incoming_validation': {'status': 'PASS', 'message_id': IN_ID, 'route': ['codex', 'deepseek']},
        'outgoing_validation': {'status': 'PASS', 'message_id': OUT_ID, 'route': ['deepseek', 'codex']},
        'saved_outgoing_revalidation': 'PASS',
        'source_envelope_raw_sha256': digest(raw),
        'saved_input_byte_identical': True,
        'outgoing_raw_sha256': digest(OUTPUT.read_bytes()),
        'excerpt_checks': excerpt_checks,
        'command_results': observations,
        'source_worktree_before': before_status,
        'source_worktree_after': after_status,
        'full_test_suite': 'NOT_RUN',
        'real_external_providers': 'NOT_RUN',
        'PR_approval_or_merge': 'NOT_RUN',
        'limitations': outgoing['payload']['capability_boundary'],
    })
    print(json.dumps({'status': 'PASS', 'input': str(RAW_COPY), 'receipt': str(RECEIPT),
                      'output': str(OUTPUT), 'validation': str(EVIDENCE),
                      'excerpt_count': len(excerpts), 'head_sha': HEAD}, ensure_ascii=False))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        failure = {'observed_at': now(), 'actual_thread': SELF,
                   'error': traceback.format_exc(), 'command_results': observations}
        failure_name = 'deepseek-failure-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json'
        new_json(RELAY / failure_name, failure)
        raise
