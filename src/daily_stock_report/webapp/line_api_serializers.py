"""Only masked service DTOs cross this private member API boundary."""


def connection_data(value):
    return {'id': str(value.connection_id), 'kind': value.kind, 'state': value.state,
            'target_suffix': value.target_suffix, 'created_at': value.created_at.isoformat(),
            'revoked_at': value.revoked_at.isoformat() if value.revoked_at else None}


def intent_data(value):
    return {'id': str(value.intent_id), 'kind': value.kind, 'state': value.state,
            'expires_at': value.expires_at.isoformat(),
            'claimed_at': value.claimed_at.isoformat() if value.claimed_at else None,
            'target_suffix': value.target_suffix}


def ticket_data(value, kind):
    return {'id': str(value.intent_id), 'kind': kind, 'message': value.message,
            'expires_at': value.expires_at.isoformat()}
