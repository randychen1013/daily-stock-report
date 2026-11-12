"""Run isolated real SQLite LINE races. No runtime database or network is used.

Execute in a fresh process; test settings and a new temporary database are the
only configuration. The regular pytest gate invokes this script automatically.
"""

import base64
import importlib
import json
import hmac
import sqlite3
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4


def main():
    with tempfile.TemporaryDirectory(prefix='line-concurrency-') as directory:
        test_settings = importlib.import_module('daily_stock_report.webapp.settings.test')
        configured = {name: getattr(test_settings, name) for name in dir(test_settings) if name.isupper()}
        configured['DATABASES'] = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(Path(directory) / 'experiment.sqlite3'), 'OPTIONS': {'timeout': 2}}}
        configured['LINE_CHANNEL_SECRET'] = 'isolated-synthetic-channel-only-2026'
        configured['LINE_BOT_USER_ID'] = 'U' + '0' * 32
        from django.conf import settings
        settings.configure(**configured)
        import django
        django.setup()
        from django.contrib.auth import get_user_model
        from django.core.management import call_command
        from django.db import connections
        from django.utils import timezone
        from daily_stock_report.webapp.line_models import LineConnection, LineIdentity, LineLinkIntent, LineLinkReceipt, LineReauthGuard
        from daily_stock_report.webapp.line_services import create_line_link_intent, receive_line_binding_webhook
        from daily_stock_report.webapp.line_connection_services import confirm_line_link_intent
        from daily_stock_report.webapp.services import ServiceConflict

        call_command('migrate', verbosity=0, interactive=False)
        with connections['default'].cursor() as cursor:
            cursor.execute('PRAGMA journal_mode=DELETE')
            if cursor.fetchone()[0] != 'delete':
                raise RuntimeError('The isolated SQLite journal mode is unavailable.')
        User = get_user_model()
        password = 'Synthetic-concurrency-only!2048'
        original_check = User.check_password
        results = []
        for case, initial_failures, use_correct in [('correct_same_intent', 0, True), ('wrong_first_failure', 0, False), ('wrong_fifth_failure', 4, False)]:
            for repeat in range(5):
                owner = User.objects.create_user(username='isolated_' + uuid4().hex, password=password)
                ticket = create_line_link_intent(owner, kind='user')
                actor = 'synthetic_' + uuid4().hex
                event = {'type': 'message', 'mode': 'active', 'webhookEventId': 'isolated_' + uuid4().hex,
                         'timestamp': 0, 'deliveryContext': {'isRedelivery': False},
                         'source': {'type': 'user', 'userId': actor},
                         'message': {'type': 'text', 'text': ticket.message}}
                body = json.dumps({'destination': settings.LINE_BOT_USER_ID, 'events': [event]}, ensure_ascii=False).encode('utf-8')
                signature = base64.b64encode(hmac.digest(settings.LINE_CHANNEL_SECRET.encode('ascii'), body, 'sha256')).decode('ascii')
                intake = receive_line_binding_webhook(body, signature)
                if intake.claimed != 1:
                    raise RuntimeError('Synthetic fixture was not claimed.')
                LineReauthGuard.objects.create(owner=owner, failed_attempts=initial_failures,
                                               window_started_at=timezone.now() if initial_failures else None)
                owner_id, intent_id = owner.pk, ticket.intent_id
                connections.close_all()
                barrier = threading.Barrier(2, timeout=10)
                lock = threading.Lock()
                outcomes = []
                checked = []
                connection_objects = []

                def gated_check(instance, candidate):
                    valid = original_check(instance, candidate)
                    with lock:
                        checked.append(True)
                    barrier.wait()
                    return valid

                def worker():
                    try:
                        local_connection = connections['default']
                        local_connection.ensure_connection()
                        with lock:
                            connection_objects.append(local_connection.connection)
                        member = User.objects.get(pk=owner_id)
                        confirm_line_link_intent(member, intent_id, password=password if use_correct else 'synthetic-wrong-value')
                        outcome = 'success'
                    except ServiceConflict as error:
                        outcome = error.code
                    except Exception as error:
                        outcome = 'unexpected_' + type(error).__name__
                    finally:
                        connections.close_all()
                    with lock:
                        outcomes.append(outcome)

                threads = [threading.Thread(target=worker, daemon=True) for _ in range(2)]
                with patch.object(User, 'check_password', gated_check):
                    for thread in threads:
                        thread.start()
                    deadline = time.monotonic() + 20
                    for thread in threads:
                        thread.join(max(0, deadline - time.monotonic()))
                    if any(thread.is_alive() for thread in threads):
                        raise RuntimeError('Concurrency experiment exceeded its bounded deadline.')
                guard = LineReauthGuard.objects.get(owner_id=owner_id)
                state = LineLinkIntent.objects.get(pk=intent_id).state
                count = LineConnection.objects.filter(owner_id=owner_id).count()
                verified = LineIdentity.objects.filter(owner_id=owner_id, verified_at__isnull=False, revoked_at__isnull=True).count()
                receipts = LineLinkReceipt.objects.filter(intent_id=intent_id).count()
                outcomes = dict(sorted(Counter(outcomes).items()))
                accepted_failures = outcomes.get('line_password_invalid', 0) + outcomes.get('line_reauth_limited', 0)
                row = {'case': case, 'repeat': repeat + 1, 'outcomes': outcomes, 'password_checks_reached': len(checked),
                       'separate_connections': len(connection_objects) == 2 and connection_objects[0] is not connection_objects[1],
                       'connections': count, 'verified_identities': verified, 'intent_state': state, 'receipts': receipts,
                       'failed_attempts': guard.failed_attempts, 'locked': guard.locked_until is not None and guard.locked_until > timezone.now()}
                if use_correct:
                    passed = outcomes == {'line_concurrent_update': 1, 'success': 1} and count == verified == 1 and state == 'confirmed' and guard.failed_attempts == 0 and not row['locked']
                else:
                    expected_error = 'line_reauth_limited' if initial_failures == 4 else 'line_password_invalid'
                    passed = outcomes == {expected_error: 1, 'line_concurrent_update': 1} and count == verified == 0 and state == 'claimed' and guard.failed_attempts == initial_failures + accepted_failures and row['locked'] == (initial_failures == 4)
                row['passed'] = passed and row['password_checks_reached'] == 2 and row['separate_connections'] and receipts == 1
                results.append(row)
                if not row['passed']:
                    print(json.dumps({'failure': row}, sort_keys=True))
                    raise RuntimeError('Concurrency invariant failed; only sanitized aggregate results were printed.')
        with connections['default'].cursor() as cursor:
            cursor.execute('PRAGMA journal_mode')
            journal_mode = cursor.fetchone()[0]
        connections.close_all()
        summary = {'status': 'passed', 'sqlite_version': sqlite3.sqlite_version, 'journal_mode': journal_mode,
                          'database': 'temporary_file', 'timeout_seconds': 2, 'hashing': 'test-settings MD5; real verification synchronized before writes',
                          'case_runs': len(results), 'all_invariants_passed': all(row['passed'] for row in results),
                          'representative_results': [results[0], results[5], results[10]],
                          'temporary_directory_cleanup': 'completed'}
    print(json.dumps(summary, sort_keys=True))


if __name__ == '__main__':
    main()
