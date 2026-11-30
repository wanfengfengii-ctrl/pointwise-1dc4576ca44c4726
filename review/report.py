import json

from review.reconcile import collect_session_facts


def build_closed_report(connection, session, version, report):
    facts = collect_session_facts(connection, session)
    emissions = sorted(facts['emissions'], key=lambda item: item['sequence'])
    result = {
        'report': report,
        'session': session,
        'version': version,
        'emissions': emissions,
        'requests': facts['requests'],
        'withdrawals': facts['withdrawals'],
    }
    carry = connection.execute(
        'SELECT * FROM carry_applications WHERE session = ?', (session,)
    ).fetchone()
    if carry is not None:
        policy = connection.execute(
            'SELECT policy FROM carry_policies WHERE session = ?', (session,)
        ).fetchone()['policy']
        result['carry'] = {
            'number': carry['number'],
            'from': carry['from_card'],
            'to': carry['to_card'],
            'policy': policy,
            'transferred': json.loads(carry['transferred']) if carry['transferred'] else [],
        }
    return result
