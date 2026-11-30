from requests.intake import (
    bind_operation_number, check_operation_number, read_operation_number,
)
from requests.membership import read_card_gate
from sessions.carry_policy import (
    compute_transferred, load_accept_receipt, read_carry_application, read_carry_policy,
    set_application, store_accept_receipt,
)
from sessions.cards import load_card_context
from sessions.console_store import BusinessError, identifier
from sessions.read_sync import sync_session_reads


def carry_receipt(application, policy):
    result = {
        'kind': 'carry',
        'number': application['number'],
        'from': application['from_card'],
        'to': application['to_card'],
        'status': 'accepted' if application['status'] != 'pending' else 'pending',
        'policy': policy,
    }
    if application['transferred'] is not None:
        result['transferred'] = application['transferred']
    return result


def pending_receipt(application, policy):
    return {
        'kind': 'carry',
        'number': application['number'],
        'from': application['from_card'],
        'to': application['to_card'],
        'status': 'pending',
        'policy': policy,
    }


def apply_carry(store, screen, number, from_card, to_card):
    identifier(number, 'number')
    identifier(from_card, 'from')
    identifier(to_card, 'to')
    with store.write() as connection:
        existing = read_operation_number(connection, number)
        if existing is not None:
            check_operation_number(existing, 'carry', from_card, to_card)
            current = read_carry_application(connection, number)
            if current['status'] != 'pending':
                snapshot = load_accept_receipt(connection, number)
                if snapshot is not None:
                    return snapshot
                return carry_receipt(current, read_carry_policy(connection, current['session'])['policy'])
            session = current['session']
            policy = read_carry_policy(connection, session)
        else:
            source = load_card_context(connection, from_card)
            target = load_card_context(connection, to_card)
            if source.session != target.session:
                raise BusinessError(400, 'invalid_carry', 'cards must share a session')
            policy = read_carry_policy(connection, source.session)
            if policy is None or policy['from_card'] != from_card or policy['to_card'] != to_card:
                raise BusinessError(400, 'carry_not_selected', number)
            if read_card_gate(connection, from_card) != 'lit':
                raise BusinessError(409, 'carry_source_not_lit', from_card)
            bind_operation_number(connection, number, 'carry', from_card, to_card)
            connection.execute(
                '''INSERT INTO carry_applications
                   (number, session, from_card, to_card, status)
                   VALUES (?, ?, ?, ?, 'pending')''',
                (number, source.session, from_card, to_card),
            )
            session = source.session
            current = read_carry_application(connection, number)
    outcome = screen.register_carry({
        'session': session,
        'from': from_card,
        'to': to_card,
        'policy': policy['policy'],
        'cutoff': policy['policy'] == 'on_accept',
    })
    if outcome is None:
        return pending_receipt(current, policy['policy'])
    with store.write() as connection:
        sync_session_reads(connection, screen, session)
        application = read_carry_application(connection, number)
        if application['status'] == 'pending':
            if policy['policy'] == 'on_accept':
                transferred = compute_transferred(connection, application['from_card'])
                set_application(connection, number, 'accepted', transferred)
            else:
                set_application(connection, number, 'accepted')
        current = read_carry_application(connection, number)
        receipt = carry_receipt(current, policy['policy'])
        if load_accept_receipt(connection, number) is None:
            store_accept_receipt(connection, number, receipt)
    return receipt
