"""Explicit shared fields; never serialize complete user or model objects."""


def strategy_data(strategy, user):
    return {'id': str(strategy.pk), 'name': strategy.name,
            'owner': {'id': strategy.owner_id, 'username': strategy.owner.username},
            'revision': strategy.revision, 'config': strategy.config,
            'can_edit': strategy.owner_id == user.pk, 'updated_at': strategy.updated_at.isoformat()}


def run_data(run):
    return {'id': str(run.pk), 'strategy_id': str(run.revision.strategy_id), 'status': run.status,
            'execution_day': run.run_day.isoformat(), 'created_at': run.created_at.isoformat(),
            'settings_revision': run.revision.revision, 'trigger': run.trigger,
            'source_snapshot_id': run.source_snapshot_id, 'build_ref': run.build_ref,
            'result_digest': run.result_digest}


def preview_data(preview):
    return {'id': str(preview.pk), 'strategy_id': str(preview.strategy_id) if preview.strategy_id else None,
            'expected_revision': preview.expected_revision, 'name': preview.name, 'config': preview.config,
            'config_digest': preview.config_digest, 'result': preview.result,
            'expires_at': preview.expires_at.isoformat(),
            'consumed_at': preview.consumed_at.isoformat() if preview.consumed_at else None}
