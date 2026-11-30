from review.reconcile import collect_session_facts


def build_closed_report(connection, session, version, report):
    facts = collect_session_facts(connection, session)
    emissions = sorted(facts['emissions'], key=lambda item: item['sequence'])
    return {
        'report': report,
        'session': session,
        'version': version,
        'emissions': emissions,
        'requests': facts['requests'],
        'withdrawals': facts['withdrawals'],
    }
